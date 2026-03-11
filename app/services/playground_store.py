"""Staged playground persistence service built on current backend DB stack."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import PlaygroundChunk, PlaygroundSession, PlaygroundSource
from app.schemas.session import SessionCreate, SessionResponse, SessionUpdate, StageUpdate
from app.schemas.source import SourceAddRequest, SourceResponse
from app.services.playground_chunking import chunk_text


async def create_session(session: AsyncSession, payload: SessionCreate) -> SessionResponse:
    row = PlaygroundSession(
        id=str(uuid.uuid4()),
        user_id=payload.user_id,
        project_id=payload.project_id,
        title=payload.title,
        idea_raw=payload.idea_raw,
        stage="ideate",
    )
    session.add(row)
    await session.flush()
    if not row.id:
        row.id = str(uuid.uuid4())
        await session.flush()
    await session.flush()
    await session.commit()
    await session.refresh(row)
    return await session_to_response(session, row)


async def list_sessions(session: AsyncSession, user_id: str, limit: int = 50) -> list[SessionResponse]:
    stmt = (
        select(PlaygroundSession)
        .where(PlaygroundSession.user_id == user_id)
        .order_by(PlaygroundSession.updated_at.desc())
        .limit(limit)
    )
    rows = (await session.execute(stmt)).scalars().all()
    responses: list[SessionResponse] = []
    for row in rows:
        responses.append(await session_to_response(session, row))
    return responses


async def get_session(session: AsyncSession, session_id: str) -> PlaygroundSession | None:
    return await session.get(PlaygroundSession, session_id)


async def get_session_response(session: AsyncSession, session_id: str) -> SessionResponse | None:
    row = await get_session(session, session_id)
    if row is None:
        return None
    return await session_to_response(session, row)


async def update_session(session: AsyncSession, row: PlaygroundSession, payload: SessionUpdate) -> SessionResponse:
    if payload.title is not None:
        row.title = payload.title
    if payload.idea_raw is not None:
        row.idea_raw = payload.idea_raw
    await session.commit()
    await session.refresh(row)
    return await session_to_response(session, row)


async def update_stage(session: AsyncSession, row: PlaygroundSession, payload: StageUpdate) -> SessionResponse:
    row.stage = payload.stage
    await session.commit()
    await session.refresh(row)
    return await session_to_response(session, row)


async def add_source(session: AsyncSession, session_id: str, payload: SourceAddRequest) -> SourceResponse:
    existing = (
        await session.execute(
            select(PlaygroundSource).where(
                PlaygroundSource.session_id == session_id,
                PlaygroundSource.external_id == payload.external_id,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        return SourceResponse.model_validate(existing)

    row = PlaygroundSource(
        id=str(uuid.uuid4()),
        session_id=session_id,
        external_id=payload.external_id,
        provider=payload.provider,
        doi=payload.doi,
        title=payload.title,
        authors=payload.authors,
        venue=payload.venue,
        year=payload.year,
        abstract=payload.abstract,
        citations_count=payload.citations_count,
        relevance_score=payload.relevance_score,
        tags=payload.tags,
        open_access_url=payload.open_access_url,
    )
    session.add(row)
    await session.flush()

    # Prime retrieval context for chat immediately from metadata when full PDF text is unavailable.
    text_parts: list[str] = []
    if payload.title:
        text_parts.append(f"Title: {payload.title}")
    if payload.abstract:
        text_parts.append(f"Abstract: {payload.abstract}")

    combined = "\n\n".join(text_parts).strip()
    if combined:
        chunks = chunk_text(combined, max_tokens=420, overlap_tokens=60)
        if not chunks:
            chunks = [{"chunk_index": 0, "content": combined, "section": None, "token_count": 0}]
        for chunk in chunks:
            session.add(
                PlaygroundChunk(
                    source_id=row.id,
                    session_id=session_id,
                    chunk_index=chunk.get("chunk_index", 0),
                    content=chunk.get("content", ""),
                    section=chunk.get("section"),
                    token_count=chunk.get("token_count", 0),
                )
            )

    await session.commit()
    await session.refresh(row)
    return SourceResponse.model_validate(row)


async def list_sources(session: AsyncSession, session_id: str) -> list[SourceResponse]:
    stmt = (
        select(PlaygroundSource)
        .where(PlaygroundSource.session_id == session_id)
        .order_by(PlaygroundSource.created_at.desc())
    )
    rows = (await session.execute(stmt)).scalars().all()
    return [SourceResponse.model_validate(row) for row in rows]


async def session_to_response(session: AsyncSession, row: PlaygroundSession) -> SessionResponse:
    source_count = (
        await session.execute(
            select(func.count(PlaygroundSource.id)).where(PlaygroundSource.session_id == row.id)
        )
    ).scalar() or 0

    return SessionResponse(
        id=row.id,
        user_id=row.user_id,
        project_id=row.project_id,
        title=row.title,
        idea_raw=row.idea_raw,
        idea_refined=row.idea_refined,
        stage=row.stage,
        created_at=row.created_at,
        updated_at=row.updated_at,
        source_count=source_count,
        idea_count=0,
        readiness_score=0.0,
    )
