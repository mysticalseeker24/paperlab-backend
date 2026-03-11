"""Staged playground chat and chunking service."""

from __future__ import annotations

from collections import Counter
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import PlaygroundChatMessage, PlaygroundChunk, PlaygroundSource
from app.schemas.chat import ChatMessageResponse
from app.services.playground_chunking import chunk_text
from app.services.playground_pdf_parser import parse_pdf
from app.utils.openrouter_client import openrouter_generate


async def rebuild_source_chunks(session: AsyncSession, source: PlaygroundSource) -> int:
    text_parts: list[str] = []
    if source.title:
        text_parts.append(f"Title: {source.title}")
    if source.abstract:
        text_parts.append(f"Abstract: {source.abstract}")

    if source.file_path:
        try:
            parsed = parse_pdf(source.file_path)
            if parsed.full_text:
                text_parts.append(parsed.full_text[:50000])
        except Exception:
            pass

    full_text = "\n\n".join([part for part in text_parts if part])
    if not full_text.strip():
        return 0

    await session.execute(delete(PlaygroundChunk).where(PlaygroundChunk.source_id == source.id))
    chunks = chunk_text(full_text, max_tokens=420, overlap_tokens=60)
    for chunk in chunks:
        session.add(
            PlaygroundChunk(
                source_id=source.id,
                session_id=source.session_id,
                chunk_index=chunk.get("chunk_index", 0),
                content=chunk.get("content", ""),
                section=chunk.get("section"),
                token_count=chunk.get("token_count", 0),
            )
        )
    await session.commit()
    return len(chunks)


def _score_chunk(query_terms: set[str], text: str) -> int:
    words = [w.lower() for w in text.split() if len(w) > 2]
    freq = Counter(words)
    return sum(freq.get(term, 0) for term in query_terms)


async def chat_with_sources(session: AsyncSession, session_id: str, message: str) -> ChatMessageResponse:
    session_sources = (
        await session.execute(select(PlaygroundSource).where(PlaygroundSource.session_id == session_id))
    ).scalars().all()

    chunks = (
        await session.execute(
            select(PlaygroundChunk).where(PlaygroundChunk.session_id == session_id).order_by(PlaygroundChunk.chunk_index.asc())
        )
    ).scalars().all()

    query_terms = {w.lower() for w in message.split() if len(w) > 2}
    ranked = sorted(chunks, key=lambda c: _score_chunk(query_terms, c.content), reverse=True)
    top_chunks = [c for c in ranked[:8] if c.content]

    context_lines = []
    citations: list[dict] = []
    for idx, chunk in enumerate(top_chunks, start=1):
        src = next((s for s in session_sources if s.id == chunk.source_id), None)
        src_title = src.title if src else "Unknown Source"
        context_lines.append(f"[Source {idx}] {src_title}\n{chunk.content[:700]}")
        citations.append(
            {
                "source_id": chunk.source_id,
                "chunk_id": chunk.id,
                "text": chunk.content[:220],
                "relevance": float(max(0.0, min(1.0, _score_chunk(query_terms, chunk.content) / 10))),
            }
        )

    if context_lines:
        context_block = "\n\n---\n\n".join(context_lines)
    else:
        source_fallback: list[str] = []
        for idx, src in enumerate(session_sources[:6], start=1):
            abstract = (src.abstract or "").strip()
            snippet = abstract[:700] if abstract else "No abstract available."
            source_fallback.append(f"[Source {idx}] {src.title}\n{snippet}")
        context_block = "\n\n---\n\n".join(source_fallback) if source_fallback else "No sources found in this session."

    prompt = (
        "You are PaperLab's research playground assistant.\n"
        "Use provided source context where available and cite as [Source N].\n"
        "If source context is missing, still provide a useful answer and suggest adding sources.\n\n"
        f"User message:\n{message}\n\n"
        f"Source context:\n{context_block}"
    )

    try:
        assistant_text = await openrouter_generate(
            prompt=prompt,
            system_prompt="Provide rigorous research assistance with concise structure and clear evidence grounding.",
            temperature=0.3,
            max_tokens=1200,
        )
    except Exception:
        assistant_text = (
            "I could not reach the model provider right now. "
            "Your session and sources are ready; please retry shortly."
        )

    user_msg = PlaygroundChatMessage(session_id=session_id, role="user", content=message, citations=[])
    assistant_msg = PlaygroundChatMessage(
        session_id=session_id,
        role="assistant",
        content=assistant_text,
        citations=citations,
        model="openrouter",
        token_usage={},
    )
    session.add(user_msg)
    session.add(assistant_msg)
    await session.commit()
    await session.refresh(assistant_msg)

    return ChatMessageResponse.model_validate(assistant_msg)


async def get_chat_history(session: AsyncSession, session_id: str, limit: int = 100) -> list[ChatMessageResponse]:
    rows = (
        await session.execute(
            select(PlaygroundChatMessage)
            .where(PlaygroundChatMessage.session_id == session_id)
            .order_by(PlaygroundChatMessage.created_at.asc())
            .limit(limit)
        )
    ).scalars().all()
    return [ChatMessageResponse.model_validate(row) for row in rows]
