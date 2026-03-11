"""
Embedding service — wraps LLM embedding functions with DB persistence.

Handles:
- Embedding generation for paper chunks
- Batch processing with progress tracking
- Caching embeddings in the database
"""

from __future__ import annotations

import uuid
import logging
from typing import Sequence
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.llm import generate_embedding, generate_embeddings_batch
from app.models.paper_chunk import PaperChunk
from app.models.source import PlaygroundSource
from app.services.chunking import chunk_text, count_tokens
from app.services.pdf_parser import parse_pdf

logger = logging.getLogger(__name__)


async def embed_and_store_chunks(
    db: AsyncSession,
    source_id: uuid.UUID,
    text: str,
    *,
    max_tokens: int = 512,
    overlap_tokens: int = 64,
) -> list[PaperChunk]:
    """
    Chunk text, generate embeddings, and persist to DB.

    Returns the created PaperChunk objects.
    """
    # Delete existing chunks for this source (re-indexing)
    existing = await db.execute(
        select(PaperChunk).where(PaperChunk.source_id == source_id)
    )
    for chunk in existing.scalars().all():
        await db.delete(chunk)
    await db.flush()

    # Chunk
    raw_chunks = chunk_text(text, max_tokens=max_tokens, overlap_tokens=overlap_tokens)
    if not raw_chunks:
        logger.warning(f"No chunks produced for source {source_id}")
        return []

    # Batch embed
    texts = [c["content"] for c in raw_chunks]
    logger.info(f"Embedding {len(texts)} chunks for source {source_id}")
    embeddings = await generate_embeddings_batch(texts)

    # Persist
    db_chunks: list[PaperChunk] = []
    for raw, embedding in zip(raw_chunks, embeddings):
        chunk = PaperChunk(
            source_id=source_id,
            chunk_index=raw["chunk_index"],
            content=raw["content"],
            section=raw.get("section"),
            token_count=raw["token_count"],
            embedding=embedding,
        )
        db.add(chunk)
        db_chunks.append(chunk)

    await db.flush()
    logger.info(f"Stored {len(db_chunks)} chunks for source {source_id}")
    return db_chunks


async def ensure_source_embedded(
    db: AsyncSession,
    source: PlaygroundSource,
    force: bool = False,
) -> int:
    """
    Ensure a source has embedded chunks.
    If chunks exist and force is False, skip. Otherwise embed title+authors+abstract.
    Returns the number of chunks.
    """
    existing = await db.execute(
        select(PaperChunk).where(PaperChunk.source_id == source.id).limit(1)
    )
    if existing.scalar_one_or_none() is not None:
        if not force:
            count_q = await db.execute(
                select(PaperChunk).where(PaperChunk.source_id == source.id)
            )
            return len(count_q.scalars().all())
        # Force re-embed: delete old chunks
        from sqlalchemy import delete
        await db.execute(
            delete(PaperChunk).where(PaperChunk.source_id == source.id)
        )
        await db.flush()

    # Prefer full parsed PDF text when we have a local file path.
    full_text = ""
    if source.file_path:
        try:
            path = Path(source.file_path)
            if path.exists() and path.suffix.lower() == ".pdf":
                parsed = parse_pdf(path)
                full_text = parsed.full_text or ""
        except Exception as exc:
            logger.info("Skipping PDF full-text parse for source %s: %s", source.id, exc)

    # Fallback rich text: title + authors + abstract.
    parts = []
    if source.title:
        parts.append(f"Title: {source.title}")
    if source.authors:
        authors = source.authors if isinstance(source.authors, str) else ", ".join(source.authors)
        parts.append(f"Authors: {authors}")
    if source.abstract:
        parts.append(f"Abstract: {source.abstract}")

    text = full_text or ("\n\n".join(parts) if parts else "")
    if not text.strip():
        text = source.title or ""
    if not text.strip():
        return 0

    chunks = await embed_and_store_chunks(db, source.id, text)
    return len(chunks)


async def get_source_chunks(
    db: AsyncSession,
    source_id: uuid.UUID,
) -> list[PaperChunk]:
    """Get all chunks for a source, ordered by chunk_index."""
    result = await db.execute(
        select(PaperChunk)
        .where(PaperChunk.source_id == source_id)
        .order_by(PaperChunk.chunk_index)
    )
    return list(result.scalars().all())
