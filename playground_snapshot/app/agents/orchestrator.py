"""
Agent Orchestrator — routes tool calls to the correct agent.

Single entry point for all tool execution. Maps tool IDs to their
owning agent, manages tool run records, and tracks costs.
"""

from __future__ import annotations

import uuid
import logging
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base import RunContext, AgentResult
from app.agents.ideation import IdeationAgent
from app.agents.literature import LiteratureAgent
from app.models.tool_run import PlaygroundToolRun

logger = logging.getLogger(__name__)

# Singleton agents
_ideation = IdeationAgent()
_literature = LiteratureAgent()

# Map every tool ID to its agent
TOOL_REGISTRY: dict[str, IdeationAgent | LiteratureAgent] = {}
for agent in [_ideation, _literature]:
    for tool_id in agent.tools:
        TOOL_REGISTRY[tool_id] = agent


def list_all_tools() -> list[dict]:
    """List all available tools across all agents."""
    tools = []
    tools.extend(_ideation.list_tools())
    tools.extend(_literature.list_tools())
    return tools


def get_tool_agent(tool_id: str):
    """Get the agent that owns a specific tool."""
    return TOOL_REGISTRY.get(tool_id)


async def execute_tool(
    db: AsyncSession,
    tool_id: str,
    session_id: uuid.UUID,
    *,
    query: str = "",
    domain: str | None = None,
    source_ids: list[uuid.UUID] | None = None,
    params: dict | None = None,
) -> dict:
    """
    Execute a tool and record the run.

    Returns the tool run response as a dict.
    """
    agent = TOOL_REGISTRY.get(tool_id)
    if agent is None:
        raise ValueError(f"Unknown tool: {tool_id}. Available: {list(TOOL_REGISTRY.keys())}")

    # Create tool run record (queued)
    run = PlaygroundToolRun(
        session_id=session_id,
        tool_id=tool_id,
        status="queued",
        input_params={
            "query": query,
            "domain": domain,
            "source_ids": [str(s) for s in (source_ids or [])],
            "params": params or {},
        },
    )
    db.add(run)
    await db.flush()

    # Build context
    ctx = RunContext(
        session_id=session_id,
        db=db,
        query=query,
        domain=domain,
        source_ids=source_ids or [],
        params=params or {},
    )

    # Mark running
    run.status = "running"
    await db.flush()

    # Execute
    result: AgentResult = await agent.run(tool_id, ctx)

    # Update run record
    run.status = result.status
    run.result = result.result
    run.error_message = result.error_message
    run.model_used = result.model_used
    run.tokens_used = result.tokens_used
    run.cost_usd = result.cost_usd
    run.duration_ms = result.duration_ms
    run.completed_at = datetime.now(timezone.utc)
    await db.flush()

    return {
        "id": str(run.id),
        "session_id": str(run.session_id),
        "tool_id": run.tool_id,
        "status": run.status,
        "result": run.result,
        "error_message": run.error_message,
        "model_used": run.model_used,
        "tokens_used": run.tokens_used,
        "cost_usd": run.cost_usd,
        "duration_ms": run.duration_ms,
        "created_at": run.created_at.isoformat() if run.created_at else None,
        "completed_at": run.completed_at.isoformat() if run.completed_at else None,
    }
