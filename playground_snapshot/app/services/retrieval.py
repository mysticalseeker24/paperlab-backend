"""
Retrieval service — vector similarity search against paper chunks.

Implements:
- Cosine similarity over JSONB embeddings
- Top-K retrieval with configurable thresholds
- Cross-source search within a session
- Reranking via LLM scoring
"""

from __future__ import annotations

import uuid
import math
import logging
from dataclasses import dataclass
from typing import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.llm import generate_embedding, generate_json
from app.models.paper_chunk import PaperChunk
from app.models.source import PlaygroundSource

logger = logging.getLogger(__name__)


@dataclass
class RetrievedChunk:
    """A chunk with its similarity score and source metadata."""
    chunk_id: uuid.UUID
    source_id: uuid.UUID
    content: str
    section: str | None
    token_count: int
    similarity: float
    source_title: str = ""
    source_authors: str = ""


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    """Compute cosine similarity between two vectors."""
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(x * x for x in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


async def retrieve_chunks(
    db: AsyncSession,
    query: str,
    *,
    session_id: uuid.UUID,
    source_ids: list[uuid.UUID] | None = None,
    top_k: int = 10,
    min_similarity: float = 0.3,
) -> list[RetrievedChunk]:
    """
    Retrieve the most relevant chunks for a query.

    Embeds the query, computes cosine similarity against all chunk embeddings,
    and returns the top_k results above min_similarity threshold.
    """
    # Embed the query
    query_embedding = await generate_embedding(query)

    # Fetch chunks
    stmt = (
        select(PaperChunk, PlaygroundSource.title, PlaygroundSource.authors)
        .join(PlaygroundSource, PaperChunk.source_id == PlaygroundSource.id)
        .where(PlaygroundSource.session_id == session_id)
    )

    if source_ids:
        stmt = stmt.where(PaperChunk.source_id.in_(source_ids))

    # Only get chunks that have embeddings
    stmt = stmt.where(PaperChunk.embedding.isnot(None))

    result = await db.execute(stmt)
    rows = result.all()

    if not rows:
        return []

    # Compute similarities
    scored: list[RetrievedChunk] = []
    for chunk, source_title, source_authors in rows:
        sim = _cosine_similarity(query_embedding, chunk.embedding)
        if sim >= min_similarity:
            authors_str = ""
            if source_authors and isinstance(source_authors, list):
                authors_str = source_authors[0] + " et al." if len(source_authors) > 1 else source_authors[0] if source_authors else ""
            scored.append(RetrievedChunk(
                chunk_id=chunk.id,
                source_id=chunk.source_id,
                content=chunk.content,
                section=chunk.section,
                token_count=chunk.token_count,
                similarity=sim,
                source_title=source_title or "",
                source_authors=authors_str,
            ))

    # Sort by similarity descending
    scored.sort(key=lambda c: c.similarity, reverse=True)
    return scored[:top_k]


async def retrieve_and_rerank(
    db: AsyncSession,
    query: str,
    *,
    session_id: uuid.UUID,
    source_ids: list[uuid.UUID] | None = None,
    top_k: int = 5,
    rerank_top: int = 15,
) -> list[RetrievedChunk]:
    """
    Two-stage retrieval: vector similarity then LLM reranking.

    1. Retrieve top rerank_top chunks by similarity
    2. Score each with LLM for relevance to the specific query
    3. Return top_k after reranking
    """
    # Stage 1: broad retrieval
    candidates = await retrieve_chunks(
        db, query,
        session_id=session_id,
        source_ids=source_ids,
        top_k=rerank_top,
        min_similarity=0.2,
    )

    if len(candidates) <= top_k:
        return candidates

    # Stage 2: LLM reranking
    chunks_text = "\n\n".join(
        f"[CHUNK {i}] (from: {c.source_title})\n{c.content[:500]}"
        for i, c in enumerate(candidates)
    )

    prompt = f"""Given the user query and the following text chunks from research papers,
rank the chunks by relevance to answering the query. Return a JSON array of chunk indices
(0-based) ordered from most relevant to least relevant.

Query: {query}

Chunks:
{chunks_text}

Return ONLY a JSON array of integers, e.g. [3, 0, 7, 1, 5]"""

    try:
        ranking, _ = await generate_json(prompt, temperature=0.1)
        if isinstance(ranking, list):
            reranked = []
            seen = set()
            for idx in ranking:
                if isinstance(idx, int) and 0 <= idx < len(candidates) and idx not in seen:
                    reranked.append(candidates[idx])
                    seen.add(idx)
            if reranked:
                return reranked[:top_k]
    except Exception as e:
        logger.warning(f"LLM rerank failed, falling back to similarity: {e}")

    return candidates[:top_k]
