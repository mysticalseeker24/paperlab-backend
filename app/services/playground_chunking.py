"""Playground text chunking utilities for staged integration."""

from __future__ import annotations

import logging
import re

logger = logging.getLogger(__name__)

try:
    import tiktoken  # type: ignore
except Exception:  # pragma: no cover - optional dependency fallback
    tiktoken = None


_encoder = None


def _get_encoder():
    global _encoder
    if tiktoken is None:
        return None
    if _encoder is None:
        _encoder = tiktoken.get_encoding("cl100k_base")
    return _encoder


def count_tokens(text: str) -> int:
    encoder = _get_encoder()
    if encoder is None:
        # Approximate fallback when tiktoken is not installed.
        return max(1, len((text or "").split()))
    return len(encoder.encode(text))


SECTION_PATTERNS = [
    r"^#{1,3}\\s+",
    r"^\\d+\\.?\\s+[A-Z]",
    r"^(?:Abstract|Introduction|Background|Related Work|Methods?|Methodology|"
    r"Experiments?|Results?|Discussion|Conclusion|References|Appendix|"
    r"Acknowledgments?|Limitations?|Future Work)\\b",
]
_section_re = re.compile("|".join(SECTION_PATTERNS), re.MULTILINE | re.IGNORECASE)


def _detect_section(text: str) -> str | None:
    first_line = text.strip().split("\n")[0] if text.strip() else ""
    if _section_re.match(first_line):
        cleaned = re.sub(r"^[#\\d.\\s]+", "", first_line).strip()
        return cleaned[:100] if cleaned else None
    return None


def chunk_text(
    text: str,
    *,
    max_tokens: int = 512,
    overlap_tokens: int = 64,
    respect_sections: bool = True,
) -> list[dict]:
    if not text or not text.strip():
        return []

    encoder = _get_encoder()

    paragraphs = re.split(r"\\n{2,}", text.strip())
    paragraphs = [p.strip() for p in paragraphs if p.strip()]
    if not paragraphs:
        return []

    chunks: list[dict] = []
    current_text = ""
    current_section: str | None = None
    current_tokens = 0
    chunk_index = 0

    def token_len(value: str) -> int:
        if encoder is None:
            return max(1, len(value.split()))
        return len(encoder.encode(value))

    def overlap_tail(value: str) -> str:
        if overlap_tokens <= 0:
            return ""
        if encoder is None:
            words = value.split()
            return " ".join(words[-overlap_tokens:])
        tail_tokens = encoder.encode(value)
        return encoder.decode(tail_tokens[-overlap_tokens:])

    for para in paragraphs:
        detected = _detect_section(para) if respect_sections else None
        para_tokens = token_len(para)

        if para_tokens > max_tokens:
            if current_text.strip():
                chunks.append(
                    {
                        "content": current_text.strip(),
                        "section": current_section,
                        "token_count": current_tokens,
                        "chunk_index": chunk_index,
                    }
                )
                chunk_index += 1
                current_text = ""
                current_tokens = 0

            if detected:
                current_section = detected

            sentences = re.split(r"(?<=[.!?])\\s+", para)
            for sentence in sentences:
                sent_tokens = token_len(sentence)
                if current_tokens + sent_tokens > max_tokens and current_text.strip():
                    chunks.append(
                        {
                            "content": current_text.strip(),
                            "section": current_section,
                            "token_count": current_tokens,
                            "chunk_index": chunk_index,
                        }
                    )
                    chunk_index += 1
                    overlap_text = overlap_tail(current_text.strip())
                    current_text = (overlap_text + " " + sentence).strip() if overlap_text else sentence
                    current_tokens = token_len(current_text)
                else:
                    current_text = (current_text + " " + sentence).strip()
                    current_tokens = token_len(current_text)
            continue

        if detected and current_text.strip() and respect_sections:
            chunks.append(
                {
                    "content": current_text.strip(),
                    "section": current_section,
                    "token_count": current_tokens,
                    "chunk_index": chunk_index,
                }
            )
            chunk_index += 1
            current_section = detected
            current_text = para
            current_tokens = para_tokens
            continue

        if detected:
            current_section = detected

        if current_tokens + para_tokens > max_tokens and current_text.strip():
            chunks.append(
                {
                    "content": current_text.strip(),
                    "section": current_section,
                    "token_count": current_tokens,
                    "chunk_index": chunk_index,
                }
            )
            chunk_index += 1
            overlap_text = overlap_tail(current_text.strip())
            current_text = (overlap_text + "\n\n" + para).strip() if overlap_text else para
            current_tokens = token_len(current_text)
        else:
            current_text = (current_text + "\n\n" + para).strip()
            current_tokens = token_len(current_text)

    if current_text.strip():
        chunks.append(
            {
                "content": current_text.strip(),
                "section": current_section,
                "token_count": current_tokens,
                "chunk_index": chunk_index,
            }
        )

    return chunks
