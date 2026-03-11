"""
Readiness endpoints — checklist management and auto-evaluation.
"""

from __future__ import annotations

import uuid
import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.readiness import PlaygroundReadinessCheck
from app.schemas.readiness import (
    ReadinessCheckResponse,
    ReadinessUpdateRequest,
    ReadinessOverview,
)
from app.agents.readiness_agent import (
    initialize_checklist,
    auto_evaluate,
    get_readiness_overview,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/readiness", tags=["readiness"])


@router.get("/{session_id}", response_model=ReadinessOverview)
async def get_readiness(
    session_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """Get current readiness overview."""
    overview = await get_readiness_overview(db, session_id)
    return overview


@router.post("/{session_id}/evaluate")
async def evaluate_readiness(
    session_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """Auto-evaluate all checklist items based on session state."""
    result = await auto_evaluate(db, session_id)
    return result


@router.put("/{session_id}/{check_key}", response_model=ReadinessCheckResponse)
async def update_check(
    session_id: uuid.UUID,
    check_key: str,
    body: ReadinessUpdateRequest,
    db: AsyncSession = Depends(get_db),
):
    """Manually update a checklist item."""
    # Ensure checklist exists
    await initialize_checklist(db, session_id)

    result = await db.execute(
        select(PlaygroundReadinessCheck).where(
            PlaygroundReadinessCheck.session_id == session_id,
            PlaygroundReadinessCheck.check_key == check_key,
        )
    )
    check = result.scalar_one_or_none()
    if check is None:
        raise HTTPException(status_code=404, detail=f"Check '{check_key}' not found")

    check.passed = body.passed
    if body.notes is not None:
        check.notes = body.notes
    check.auto_evaluated = False  # Manual override
    await db.flush()

    return check
