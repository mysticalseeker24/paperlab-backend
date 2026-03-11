"""
Source Chat Agent — RAG-powered chat grounded in paper sources.

Flow:
1. Embed query
2. Retrieve relevant chunks from session sources
3. Build grounded prompt with retrieved context
4. Generate answer with inline citations
5. Stream response via SSE
"""

from __future__ import annotations

import uuid
import logging
from typing import AsyncIterator

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base import _track_usage
from app.core.llm import generate_text, generate_stream
from app.models.chat import PlaygroundChatMessage
from app.models.source import PlaygroundSource
from app.services.retrieval import retrieve_and_rerank, RetrievedChunk
from app.services.embedding import ensure_source_embedded

logger = logging.getLogger(__name__)

SYSTEM_INSTRUCTION = (
    "You are a highly knowledgeable AI research assistant embedded in a research workspace. "
    "Your role is to help researchers deeply understand their paper collection, identify patterns, "
    "synthesize findings across sources, and provide expert-level research analysis.\n\n"
    "GUIDELINES:\n"
    "- When source excerpts are provided, ground your analysis in them using [Source N] citations\n"
    "- Go beyond surface-level summaries — analyze methods, compare approaches, identify gaps\n"
    "- Supplement source content with your broader research knowledge when it adds value\n"
    "- Clearly distinguish between what the sources state and your expert interpretation\n"
    "- Structure responses with clear sections for complex questions\n"
    "- If sources are limited, provide a thorough answer using your knowledge and note which parts come from the sources vs your training\n"
    "- Be specific about methodologies, metrics, datasets, and experimental details\n"
    "- Proactively suggest related concepts, potential research directions, or methodological considerations"
)


async def chat_respond(
    db: AsyncSession,
    session_id: uuid.UUID,
    message: str,
    source_ids: list[uuid.UUID] | None = None,
) -> tuple[str, list[dict], dict]:
    """
    Generate a grounded response to a user message.

    Returns:
        (response_text, citations, usage_metadata)
    """
    # Attempt to embed sources (non-fatal if embedding fails)
    sources_q = await db.execute(
        select(PlaygroundSource).where(PlaygroundSource.session_id == session_id)
    )
    sources = sources_q.scalars().all()
    for source in sources:
        try:
            await ensure_source_embedded(db, source)
        except Exception as e:
            logger.warning("Embedding failed for source %s, skipping RAG for it: %s", source.id, e)

    # Retrieve relevant chunks (may be empty if embeddings failed)
    chunks: list[RetrievedChunk] = []
    try:
        chunks = await retrieve_and_rerank(
            db, message,
            session_id=session_id,
            source_ids=source_ids,
            top_k=8,
        )
    except Exception as e:
        logger.warning("Retrieval failed, proceeding without RAG context: %s", e)

    # Build prompt — with or without source context
    if chunks:
        context_block = _build_context_block(chunks)
        prompt = f"""You have the following research paper excerpts from the user's source library:

{context_block}

User Question: {message}

Instructions:
- Provide a thorough, research-quality answer that synthesizes information across the provided sources
- Use [Source N] citations when referencing specific content from the excerpts
- If the excerpts contain relevant methods, results, or findings — analyze and compare them
- Supplement with your broader research knowledge when it adds context or depth
- Clearly note when you're drawing from your general knowledge vs the provided sources
- Structure your response clearly with key points, comparisons, or analysis as appropriate
- Be specific about methodologies, metrics, and experimental details when available"""
    else:
        # Fallback: use source metadata (titles/abstracts) directly
        source_context = _build_source_metadata_context(sources)
        if source_context:
            prompt = f"""The user has the following research papers in their workspace:

{source_context}

User Question: {message}

Instructions:
- Draw on both the paper metadata above AND your broader research knowledge to give a thorough answer
- Reference specific papers by title and author when relevant
- Provide substantive analysis — discuss methodologies, key contributions, relationships between papers
- Suggest how these papers relate to the user's question and what additional papers or approaches they should consider
- Be specific and research-oriented, not generic"""
        else:
            prompt = f"""User Question: {message}

You are a research assistant in a paper analysis workspace. The user hasn't added source papers yet.
Provide a thorough, expert-level answer drawing on your research knowledge.
Suggest specific papers, methods, or approaches they should look into.
Recommend they add relevant papers in the Discover phase so you can provide source-grounded analysis."""

    response, usage = await generate_text(
        prompt,
        system_instruction=SYSTEM_INSTRUCTION,
        temperature=0.5,
        max_output_tokens=4096,
    )

    citations = _extract_citations(chunks) if chunks else []

    # Save messages to DB
    user_msg = PlaygroundChatMessage(
        session_id=session_id,
        role="user",
        content=message,
    )
    assistant_msg = PlaygroundChatMessage(
        session_id=session_id,
        role="assistant",
        content=response,
        citations=citations,
        model=usage.get("model"),
        token_usage=usage,
    )
    db.add(user_msg)
    db.add(assistant_msg)
    await db.flush()

    return response, citations, usage


async def chat_stream(
    db: AsyncSession,
    session_id: uuid.UUID,
    message: str,
    source_ids: list[uuid.UUID] | None = None,
) -> AsyncIterator[dict]:
    """
    Stream a grounded response as SSE events.

    Yields dicts with:
        {"event": "token"|"citation"|"done"|"error", "data": ...}
    """
    # Attempt to embed sources (non-fatal)
    sources_q = await db.execute(
        select(PlaygroundSource).where(PlaygroundSource.session_id == session_id)
    )
    sources = sources_q.scalars().all()
    for source in sources:
        try:
            await ensure_source_embedded(db, source)
        except Exception as e:
            logger.warning("Embedding failed for source %s in stream: %s", source.id, e)

    # Retrieve (may be empty)
    chunks: list[RetrievedChunk] = []
    try:
        chunks = await retrieve_and_rerank(
            db, message,
            session_id=session_id,
            source_ids=source_ids,
            top_k=8,
        )
    except Exception as e:
        logger.warning("Retrieval failed in stream, proceeding without RAG: %s", e)

    # Build prompt — with or without RAG context
    if chunks:
        context_block = _build_context_block(chunks)
        prompt = f"""You have the following research paper excerpts from the user's source library:

{context_block}

User Question: {message}

Instructions:
- Provide a thorough, research-quality answer that synthesizes information across the provided sources
- Use [Source N] citations when referencing specific content from the excerpts
- If the excerpts contain relevant methods, results, or findings — analyze and compare them
- Supplement with your broader research knowledge when it adds context or depth
- Clearly note when you're drawing from your general knowledge vs the provided sources
- Structure your response clearly with key points, comparisons, or analysis as appropriate
- Be specific about methodologies, metrics, and experimental details when available"""
    else:
        source_context = _build_source_metadata_context(sources)
        if source_context:
            prompt = f"""The user has the following research papers in their workspace:

{source_context}

User Question: {message}

Instructions:
- Draw on both the paper metadata above AND your broader research knowledge to give a thorough answer
- Reference specific papers by title and author when relevant
- Provide substantive analysis — discuss methodologies, key contributions, relationships between papers
- Suggest how these papers relate to the user's question and what additional papers or approaches they should consider
- Be specific and research-oriented, not generic"""
        else:
            prompt = f"""User Question: {message}

You are a research assistant in a paper analysis workspace. The user hasn't added source papers yet.
Provide a thorough, expert-level answer drawing on your research knowledge.
Suggest specific papers, methods, or approaches they should look into.
Recommend they add relevant papers in the Discover phase so you can provide source-grounded analysis."""

    # Save user message
    user_msg = PlaygroundChatMessage(
        session_id=session_id,
        role="user",
        content=message,
    )
    db.add(user_msg)
    await db.flush()

    # Emit citations first (if we have them)
    citations = _extract_citations(chunks) if chunks else []
    for citation in citations:
        yield {"event": "citation", "data": citation}

    # Stream tokens
    full_response = ""
    try:
        async for token in generate_stream(
            prompt,
            system_instruction=SYSTEM_INSTRUCTION,
            temperature=0.5,
            max_output_tokens=4096,
        ):
            full_response += token
            yield {"event": "token", "data": token}
    except Exception as e:
        logger.error(f"Stream error: {e}")
        yield {"event": "error", "data": str(e)}
        return

    # Save assistant message
    assistant_msg = PlaygroundChatMessage(
        session_id=session_id,
        role="assistant",
        content=full_response,
        citations=citations,
    )
    db.add(assistant_msg)
    await db.flush()

    yield {"event": "done", "data": ""}


def _build_context_block(chunks: list[RetrievedChunk]) -> str:
    """Format retrieved chunks as numbered source context."""
    lines = []
    for i, chunk in enumerate(chunks, 1):
        header = f"[Source {i}] {chunk.source_title}"
        if chunk.source_authors:
            header += f" — {chunk.source_authors}"
        if chunk.section:
            header += f" (Section: {chunk.section})"
        lines.append(f"{header}\n{chunk.content}")
    return "\n\n---\n\n".join(lines)


def _extract_citations(chunks: list[RetrievedChunk]) -> list[dict]:
    """Build citation metadata from retrieved chunks."""
    return [
        {
            "source_id": str(c.source_id),
            "chunk_id": str(c.chunk_id),
            "text": c.content[:200],
            "relevance": round(c.similarity, 3),
            "source_title": c.source_title,
            "section": c.section,
        }
        for c in chunks
    ]


def _build_source_metadata_context(sources: list) -> str:
    """Build a context string from source metadata (titles, abstracts) as fallback."""
    if not sources:
        return ""
    lines = []
    for i, source in enumerate(sources, 1):
        title = source.title or "Untitled"
        authors = source.authors or []
        if isinstance(authors, list):
            authors_str = ", ".join(authors[:3])
            if len(authors) > 3:
                authors_str += " et al."
        else:
            authors_str = str(authors)
        abstract = source.abstract or ""
        venue = source.venue or ""
        year = source.year or ""
        doi = getattr(source, 'doi', None) or ""
        lines.append(
            f"[Paper {i}] {title}\n"
            f"  Authors: {authors_str}\n"
            f"  Venue: {venue} {year}\n"
            f"  DOI: {doi}\n"
            f"  Abstract: {abstract}"
        )
    return "\n\n".join(lines)
