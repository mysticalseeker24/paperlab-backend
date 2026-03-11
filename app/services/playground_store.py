"""Staged playground persistence service built on current backend DB stack."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import PlaygroundSession, PlaygroundSource
from app.schemas.session import SessionCreate, SessionResponse, SessionUpdate, StageUpdate
from app.schemas.source import SourceAddRequest, SourceResponse


async def create_session(session: AsyncSession, payload: SessionCreate) -> SessionResponse:
    row = PlaygroundSession(
        user_id=payload.user_id,
        project_id=payload.project_id,
        title=payload.title,
        idea_raw=payload.idea_raw,
        stage="ideate",
    )
    session.add(row)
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
    row = PlaygroundSource(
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
