"""
Gemini LLM client — unified interface for text generation and embeddings.

Uses the new google.genai SDK with native async support.
No LangChain. Features:
- Automatic model routing (cheap vs premium)
- Token counting
- Structured JSON output parsing
- Retry with exponential backoff
- Native async streaming
"""

from __future__ import annotations

import json
import asyncio
import logging
from typing import AsyncIterator

from google import genai
from google.genai import types

from app.config import get_settings

logger = logging.getLogger(__name__)

_client: genai.Client | None = None


def _strip_json_wrappers(text: str) -> str:
    cleaned = text.strip()
    if cleaned.startswith("```json"):
        cleaned = cleaned[7:]
    if cleaned.startswith("```"):
        cleaned = cleaned[3:]
    if cleaned.endswith("```"):
        cleaned = cleaned[:-3]
    return cleaned.strip()


def _extract_json_candidate(text: str) -> str:
    """Extract likely JSON object/array boundaries from mixed output."""
    cleaned = _strip_json_wrappers(text)
    starts = [idx for idx in [cleaned.find("{"), cleaned.find("[")] if idx != -1]
    if not starts:
        return cleaned
    start = min(starts)

    end_obj = cleaned.rfind("}")
    end_arr = cleaned.rfind("]")
    end = max(end_obj, end_arr)
    if end == -1 or end <= start:
        return cleaned[start:]
    return cleaned[start : end + 1].strip()


def _is_quota_error(exc: Exception) -> bool:
    text = str(exc).upper()
    return "RESOURCE_EXHAUSTED" in text or "QUOTA EXCEEDED" in text


def _is_rate_limit_error(exc: Exception) -> bool:
    text = str(exc).upper()
    return "429" in text or "TOO MANY REQUESTS" in text


def _get_client() -> genai.Client:
    global _client
    if _client is None:
        settings = get_settings()
        _client = genai.Client(api_key=settings.gemini_api_key)
    return _client


async def generate_text(
    prompt: str,
    *,
    system_instruction: str | None = None,
    premium: bool = False,
    temperature: float = 0.7,
    max_output_tokens: int = 4096,
    retries: int = 3,
) -> tuple[str, dict]:
    """
    Generate text from Gemini.

    Returns:
        (text, usage_metadata) where usage_metadata contains token counts.
    """
    settings = get_settings()
    model_name = settings.gemini_model_premium if premium else settings.gemini_model_default
    client = _get_client()

    config = types.GenerateContentConfig(
        temperature=temperature,
        max_output_tokens=max_output_tokens,
        system_instruction=system_instruction,
    )

    last_error = None
    for attempt in range(retries):
        try:
            response = await client.aio.models.generate_content(
                model=model_name,
                contents=prompt,
                config=config,
            )
            text = response.text or ""
            usage = {}
            if response.usage_metadata:
                usage = {
                    "prompt_tokens": response.usage_metadata.prompt_token_count or 0,
                    "completion_tokens": response.usage_metadata.candidates_token_count or 0,
                    "total_tokens": response.usage_metadata.total_token_count or 0,
                    "model": model_name,
                }
            return text, usage
        except Exception as e:
            last_error = e
            logger.warning("Gemini attempt %d/%d failed: %s", attempt + 1, retries, e)
            # Quota-exhausted requests are not recoverable via retries in the same window.
            if _is_quota_error(e):
                raise RuntimeError(
                    "Gemini quota exhausted. Add billing/credits or switch to another API key/model."
                )
            # For generic rate-limits, fail fast after the first retry loop iteration.
            if _is_rate_limit_error(e) and attempt >= 1:
                break
            if attempt < retries - 1:
                await asyncio.sleep(2 ** attempt)

    raise RuntimeError(f"Gemini generation failed after {retries} attempts: {last_error}")


async def generate_json(
    prompt: str,
    *,
    system_instruction: str | None = None,
    premium: bool = False,
    temperature: float = 0.3,
    max_output_tokens: int = 4096,
) -> tuple[dict | list, dict]:
    """
    Generate structured JSON from Gemini.
    Parses the response and returns (parsed_json, usage_metadata).
    """
    full_prompt = (
        f"{prompt}\n\n"
        "IMPORTANT: Respond ONLY with valid JSON. No markdown, no code fences, no explanation."
    )

    text, usage = await generate_text(
        full_prompt,
        system_instruction=system_instruction,
        premium=premium,
        temperature=temperature,
        max_output_tokens=max_output_tokens,
    )

    cleaned = _extract_json_candidate(text)
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        logger.error("Failed to parse Gemini JSON response: %s", cleaned[:500])

        repair_prompt = (
            "You are a strict JSON repair engine. Fix the following malformed JSON so it is valid JSON "
            "while preserving the original structure and intent as much as possible. "
            "Return ONLY valid JSON, no explanation.\n\n"
            f"{cleaned[:12000]}"
        )
        repaired_text, repair_usage = await generate_text(
            repair_prompt,
            system_instruction="Return only valid JSON.",
            premium=premium,
            temperature=0.0,
            max_output_tokens=max_output_tokens,
            retries=2,
        )
        repaired_cleaned = _extract_json_candidate(repaired_text)
        try:
            parsed = json.loads(repaired_cleaned)
            usage = {
                "prompt_tokens": usage.get("prompt_tokens", 0) + repair_usage.get("prompt_tokens", 0),
                "completion_tokens": usage.get("completion_tokens", 0) + repair_usage.get("completion_tokens", 0),
                "total_tokens": usage.get("total_tokens", 0) + repair_usage.get("total_tokens", 0),
                "model": repair_usage.get("model") or usage.get("model"),
            }
        except json.JSONDecodeError:
            raise ValueError(f"LLM returned invalid JSON: {cleaned[:200]}")

    return parsed, usage


async def generate_stream(
    prompt: str,
    *,
    system_instruction: str | None = None,
    premium: bool = False,
    temperature: float = 0.7,
    max_output_tokens: int = 4096,
) -> AsyncIterator[str]:
    """
    Stream text tokens from Gemini.
    Yields text chunks as they arrive.
    """
    settings = get_settings()
    model_name = settings.gemini_model_premium if premium else settings.gemini_model_default
    client = _get_client()

    config = types.GenerateContentConfig(
        temperature=temperature,
        max_output_tokens=max_output_tokens,
        system_instruction=system_instruction,
    )

    async for chunk in client.aio.models.generate_content_stream(
        model=model_name,
        contents=prompt,
        config=config,
    ):
        if chunk.text:
            yield chunk.text


async def generate_embedding(
    text: str,
    *,
    model_name: str | None = None,
) -> list[float]:
    """Generate a single text embedding vector."""
    settings = get_settings()
    model = model_name or settings.gemini_embedding_model
    client = _get_client()
    response = await client.aio.models.embed_content(
        model=model,
        contents=text,
        config=types.EmbedContentConfig(task_type="RETRIEVAL_DOCUMENT"),
    )
    return list(response.embeddings[0].values)


async def generate_embeddings_batch(
    texts: list[str],
    *,
    model_name: str | None = None,
    batch_size: int = 50,
) -> list[list[float]]:
    """Generate embeddings for a batch of texts."""
    settings = get_settings()
    model = model_name or settings.gemini_embedding_model
    client = _get_client()
    all_embeddings: list[list[float]] = []

    for i in range(0, len(texts), batch_size):
        batch = texts[i : i + batch_size]
        for text in batch:
            response = await client.aio.models.embed_content(
                model=model,
                contents=text,
                config=types.EmbedContentConfig(task_type="RETRIEVAL_DOCUMENT"),
            )
            all_embeddings.append(list(response.embeddings[0].values))

    return all_embeddings
