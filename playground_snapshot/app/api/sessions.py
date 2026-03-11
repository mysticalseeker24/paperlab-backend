"""
Session endpoints — CRUD, idea refinement, stage management.
"""

from __future__ import annotations

import uuid
import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.session import PlaygroundSession
from app.models.source import PlaygroundSource
from app.models.idea import PlaygroundIdea
from app.models.chat import PlaygroundChatMessage
from app.models.tool_run import PlaygroundToolRun
from app.models.readiness import PlaygroundReadinessCheck
from app.schemas.session import (
    SessionCreate,
    SessionUpdate,
    SessionResponse,
    StageUpdate,
    IdeaRefineRequest,
    IdeaRefineResponse,
    ProgressResponse,
)
from app.core.llm import generate_json
from app.agents.base import _track_usage

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/sessions", tags=["sessions"])


@router.post("", response_model=SessionResponse, status_code=201)
async def create_session(
    body: SessionCreate,
    db: AsyncSession = Depends(get_db),
):
    """Create a new playground session."""
    session = PlaygroundSession(
        user_id=body.user_id,
        project_id=body.project_id,
        title=body.title,
        idea_raw=body.idea_raw,
    )
    db.add(session)
    await db.flush()
    return _session_to_response(session)


@router.get("", response_model=list[SessionResponse])
async def list_sessions(
    user_id: str = "default-user",
    db: AsyncSession = Depends(get_db),
):
    """List all sessions for a user."""
    result = await db.execute(
        select(PlaygroundSession)
        .where(PlaygroundSession.user_id == user_id)
        .order_by(PlaygroundSession.updated_at.desc())
    )
    sessions = result.scalars().all()
    return [_session_to_response(s) for s in sessions]


@router.get("/{session_id}", response_model=SessionResponse)
async def get_session(
    session_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """Get a specific session."""
    session = await _get_session_or_404(session_id, db)
    return await _session_to_response_full(session, db)


@router.patch("/{session_id}", response_model=SessionResponse)
async def update_session(
    session_id: uuid.UUID,
    body: SessionUpdate,
    db: AsyncSession = Depends(get_db),
):
    """Update session title or idea."""
    session = await _get_session_or_404(session_id, db)
    if body.title is not None:
        session.title = body.title
    if body.idea_raw is not None:
        session.idea_raw = body.idea_raw
    await db.flush()
    # Ensure server-side defaults (e.g. updated_at) are loaded in async context.
    await db.refresh(session)
    return await _session_to_response_full(session, db)


@router.delete("/{session_id}", status_code=204)
async def delete_session(
    session_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """Delete a session and all related data."""
    session = await _get_session_or_404(session_id, db)
    await db.delete(session)
    await db.flush()


@router.put("/{session_id}/stage", response_model=SessionResponse)
async def update_stage(
    session_id: uuid.UUID,
    body: StageUpdate,
    db: AsyncSession = Depends(get_db),
):
    """Update the current phase/stage of the session."""
    session = await _get_session_or_404(session_id, db)
    session.stage = body.stage
    await db.flush()
    await db.refresh(session)
    return await _session_to_response_full(session, db)


@router.post("/{session_id}/refine-idea", response_model=IdeaRefineResponse)
async def refine_idea(
    session_id: uuid.UUID,
    body: IdeaRefineRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Use AI to refine a research idea into structured hypotheses.
    """
    session = await _get_session_or_404(session_id, db)

    prompt = f"""Refine this research idea into a precise, testable research statement with hypotheses.

Research Idea: {body.idea_text}
{f"Domain: {body.domain}" if body.domain else ""}
{f"Target Venue: {body.target_venue}" if body.target_venue else ""}
{f"Paper Type: {body.paper_type}" if body.paper_type else ""}

Return a JSON object with:
{{
  "refined_statement": "A precise 2-3 sentence research statement that is specific and falsifiable",
  "hypotheses": [
    {{"id": "H1", "text": "Specific testable hypothesis", "testability": 0.0-1.0, "risk_level": "low|medium|high"}}
  ],
  "novelty_risk": "A brief assessment of novelty and risk",
  "recommended_tools": ["tool-id-1", "tool-id-2"],
  "domain": "Detected or specified domain"
}}

Generate 2-4 hypotheses. Recommend tools from: topic-explorer, trend-analyzer, gap-finder, contradiction-detector, novelty-estimator, impact-predictor, funding-scanner, open-problem-miner."""

    system = (
        "You are an expert research advisor. Refine research ideas into precise, "
        "testable statements suitable for top-tier academic venues. Be specific and rigorous."
    )

    result, usage = await generate_json(prompt, system_instruction=system)

    # Save the refined idea
    session.idea_refined = result.get("refined_statement", "")
    session.idea_raw = body.idea_text

    # Save as an idea record
    idea = PlaygroundIdea(
        session_id=session_id,
        title=result.get("refined_statement", "")[:200],
        description=result.get("refined_statement", ""),
        hypotheses=result.get("hypotheses", []),
        analysis={"novelty_risk": result.get("novelty_risk"), "recommended_tools": result.get("recommended_tools")},
    )
    db.add(idea)
    await db.flush()

    return IdeaRefineResponse(**result)


@router.get("/{session_id}/progress", response_model=ProgressResponse)
async def get_progress(
    session_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """Get progress overview for a session."""
    session = await _get_session_or_404(session_id, db)

    source_count = (await db.execute(
        select(func.count(PlaygroundSource.id)).where(PlaygroundSource.session_id == session_id)
    )).scalar() or 0

    idea_count = (await db.execute(
        select(func.count(PlaygroundIdea.id)).where(PlaygroundIdea.session_id == session_id)
    )).scalar() or 0

    msg_count = (await db.execute(
        select(func.count(PlaygroundChatMessage.id)).where(PlaygroundChatMessage.session_id == session_id)
    )).scalar() or 0

    tool_run_count = (await db.execute(
        select(func.count(PlaygroundToolRun.id)).where(PlaygroundToolRun.session_id == session_id)
    )).scalar() or 0

    checks = (await db.execute(
        select(PlaygroundReadinessCheck).where(PlaygroundReadinessCheck.session_id == session_id)
    )).scalars().all()
    checks_total = len(checks)
    checks_completed = sum(1 for c in checks if c.passed)
    readiness_score = round(checks_completed / checks_total * 100, 1) if checks_total > 0 else 0.0

    return ProgressResponse(
        session_id=session_id,
        stage=session.stage,
        sources_count=source_count,
        ideas_count=idea_count,
        messages_count=msg_count,
        tool_runs_count=tool_run_count,
        readiness_score=readiness_score,
        checks_completed=checks_completed,
        checks_total=checks_total,
    )


# ── Helpers ──

async def _get_session_or_404(
    session_id: uuid.UUID,
    db: AsyncSession,
) -> PlaygroundSession:
    result = await db.execute(
        select(PlaygroundSession).where(PlaygroundSession.id == session_id)
    )
    session = result.scalar_one_or_none()
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return session


def _session_to_response(session: PlaygroundSession) -> SessionResponse:
    return SessionResponse(
        id=session.id,
        user_id=session.user_id,
        project_id=session.project_id,
        title=session.title,
        idea_raw=session.idea_raw,
        idea_refined=session.idea_refined,
        stage=session.stage,
        created_at=session.created_at,
        updated_at=session.updated_at,
    )


async def _session_to_response_full(
    session: PlaygroundSession,
    db: AsyncSession,
) -> SessionResponse:
    source_count = (await db.execute(
        select(func.count(PlaygroundSource.id)).where(PlaygroundSource.session_id == session.id)
    )).scalar() or 0

    idea_count = (await db.execute(
        select(func.count(PlaygroundIdea.id)).where(PlaygroundIdea.session_id == session.id)
    )).scalar() or 0

    checks = (await db.execute(
        select(PlaygroundReadinessCheck).where(PlaygroundReadinessCheck.session_id == session.id)
    )).scalars().all()
    checks_total = len(checks)
    checks_completed = sum(1 for c in checks if c.passed)
    score = round(checks_completed / checks_total * 100, 1) if checks_total > 0 else 0.0

    return SessionResponse(
        id=session.id,
        user_id=session.user_id,
        project_id=session.project_id,
        title=session.title,
        idea_raw=session.idea_raw,
        idea_refined=session.idea_refined,
        stage=session.stage,
        created_at=session.created_at,
        updated_at=session.updated_at,
        source_count=source_count,
        idea_count=idea_count,
        readiness_score=score,
    )
