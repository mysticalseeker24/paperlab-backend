"""
Tool endpoints — run any of the 14 tools, get run status.
"""

from __future__ import annotations

import uuid
import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.tool_run import PlaygroundToolRun
from app.schemas.tool_run import ToolRunRequest, ToolRunResponse
from app.agents.orchestrator import execute_tool, list_all_tools

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/tools", tags=["tools"])


@router.get("")
async def get_available_tools():
    """List all available tools."""
    return {"tools": list_all_tools()}


@router.post("/{tool_id}", response_model=ToolRunResponse)
async def run_tool(
    tool_id: str,
    body: ToolRunRequest,
    db: AsyncSession = Depends(get_db),
):
    """Execute a specific tool."""
    try:
        result = await execute_tool(
            db,
            tool_id,
            body.session_id,
            query=body.query,
            domain=body.domain,
            source_ids=body.source_ids,
            params={
                **body.params,
                "year_from": body.year_from,
                "year_to": body.year_to,
            },
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    return result


@router.get("/runs/{session_id}", response_model=list[ToolRunResponse])
async def list_tool_runs(
    session_id: uuid.UUID,
    tool_id: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    """List tool runs for a session."""
    stmt = select(PlaygroundToolRun).where(
        PlaygroundToolRun.session_id == session_id
    )
    if tool_id:
        stmt = stmt.where(PlaygroundToolRun.tool_id == tool_id)
    stmt = stmt.order_by(PlaygroundToolRun.created_at.desc())

    result = await db.execute(stmt)
    return result.scalars().all()


@router.get("/runs/{session_id}/{run_id}", response_model=ToolRunResponse)
async def get_tool_run(
    session_id: uuid.UUID,
    run_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """Get a specific tool run."""
    result = await db.execute(
        select(PlaygroundToolRun).where(
            PlaygroundToolRun.id == run_id,
            PlaygroundToolRun.session_id == session_id,
        )
    )
    run = result.scalar_one_or_none()
    if run is None:
        raise HTTPException(status_code=404, detail="Tool run not found")
    return run
