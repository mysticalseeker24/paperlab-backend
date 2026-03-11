"""Staged playground tool execution and run-history persistence."""

from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import PlaygroundChunk, PlaygroundSource, PlaygroundToolRun
from app.schemas.source import SourceSearchRequest
from app.schemas.tool_run import ToolRunRequest
from app.services.playground_discovery import search_sources
from app.services.playground_readiness import evaluate_readiness
from app.services.playground_store import get_session


ALLOWED_TOOL_IDS = {"source-search", "source-stats", "readiness-check"}
ALLOWED_PROVIDERS = {"openalex", "semantic_scholar", "crossref", "arxiv"}
ALLOWED_SORT_BY = {"relevance", "citations", "year"}


def _as_int(value: Any, *, default: int, min_value: int, max_value: int) -> int:
    try:
        parsed = int(value)
    except Exception:
        parsed = default
    return max(min_value, min(max_value, parsed))


def validate_tool_request(tool_id: str, body: ToolRunRequest) -> dict[str, Any]:
    if tool_id not in ALLOWED_TOOL_IDS:
        raise ValueError(f"Unknown tool_id: {tool_id}")

    params = body.params if isinstance(body.params, dict) else {}

    if body.year_from and body.year_to and body.year_from > body.year_to:
        raise ValueError("year_from cannot be greater than year_to")

    if tool_id == "source-search":
        if len((body.query or "").strip()) < 2:
            raise ValueError("source-search requires query with at least 2 characters")

        raw_providers = params.get("providers")
        providers: list[str] | None = None
        if raw_providers is not None:
            if not isinstance(raw_providers, list):
                raise ValueError("providers must be a list when provided")
            providers = [str(p) for p in raw_providers if str(p) in ALLOWED_PROVIDERS]
            if not providers:
                raise ValueError("providers did not contain any supported provider")

        sort_by = str(params.get("sort_by", "relevance"))
        if sort_by not in ALLOWED_SORT_BY:
            raise ValueError("sort_by must be one of relevance, citations, year")

        limit = _as_int(params.get("limit", 20), default=20, min_value=1, max_value=50)

        return {
            "providers": providers,
            "sort_by": sort_by,
            "limit": limit,
        }

    # Non-search tools should ignore query/filters to keep behavior deterministic.
    return {}


def list_available_tools() -> list[dict[str, Any]]:
    return [
        {
            "id": "source-search",
            "label": "Source Search",
            "description": "Federated paper discovery across supported providers.",
            "stage": "sources",
        },
        {
            "id": "source-stats",
            "label": "Source Stats",
            "description": "Returns source/chunk counts for the session.",
            "stage": "sources",
        },
        {
            "id": "readiness-check",
            "label": "Readiness Check",
            "description": "Runs the staged readiness evaluation for the session.",
            "stage": "readiness",
        },
    ]


async def _compute_source_stats(db: AsyncSession, session_id: str) -> dict[str, Any]:
    source_count = (
        await db.execute(select(func.count(PlaygroundSource.id)).where(PlaygroundSource.session_id == session_id))
    ).scalar_one()
    chunk_count = (
        await db.execute(select(func.count(PlaygroundChunk.id)).where(PlaygroundChunk.session_id == session_id))
    ).scalar_one()

    return {
        "source_count": int(source_count or 0),
        "chunk_count": int(chunk_count or 0),
    }


async def execute_tool_run(db: AsyncSession, tool_id: str, body: ToolRunRequest) -> PlaygroundToolRun:
    normalized = validate_tool_request(tool_id, body)
    session_id = str(body.session_id)
    session = await get_session(db, session_id)
    if session is None:
        raise ValueError("Playground session not found")

    run = PlaygroundToolRun(
        id=str(uuid.uuid4()),
        session_id=session_id,
        tool_id=tool_id,
        status="running",
        result_payload=None,
        model_used="internal-playground-tools",
    )
    db.add(run)
    await db.flush()

    started = time.perf_counter()
    try:
        if tool_id == "source-search":
            req = SourceSearchRequest(
                query=body.query,
                providers=normalized.get("providers"),
                limit=normalized.get("limit", 20),
                year_from=body.year_from,
                year_to=body.year_to,
                sort_by=normalized.get("sort_by", "relevance"),
            )
            search_result = await search_sources(req)
            result_payload = search_result.model_dump()
        elif tool_id == "source-stats":
            result_payload = await _compute_source_stats(db, session_id)
        elif tool_id == "readiness-check":
            readiness = await evaluate_readiness(db, session_id)
            result_payload = readiness.model_dump()
        else:
            raise ValueError(f"Unknown tool_id: {tool_id}")

        run.status = "completed"
        run.result_payload = result_payload
        run.error_message = None
    except Exception as exc:
        run.status = "failed"
        run.result_payload = None
        run.error_message = str(exc)
    finally:
        run.duration_ms = int((time.perf_counter() - started) * 1000)
        run.completed_at = datetime.now(timezone.utc)

    await db.commit()
    await db.refresh(run)
    return run


async def list_tool_runs(db: AsyncSession, session_id: str, tool_id: str | None = None) -> list[PlaygroundToolRun]:
    stmt = select(PlaygroundToolRun).where(PlaygroundToolRun.session_id == session_id)
    if tool_id:
        stmt = stmt.where(PlaygroundToolRun.tool_id == tool_id)
    stmt = stmt.order_by(PlaygroundToolRun.created_at.desc())

    rows = await db.execute(stmt)
    return list(rows.scalars().all())


async def get_tool_run(db: AsyncSession, session_id: str, run_id: str) -> PlaygroundToolRun | None:
    row = await db.execute(
        select(PlaygroundToolRun).where(
            PlaygroundToolRun.id == run_id,
            PlaygroundToolRun.session_id == session_id,
        )
    )
    return row.scalar_one_or_none()
