"""
Agent base classes — no LangChain, custom tool-call framework.

Provides:
- RunContext: shared context for a single agent run
- ToolSpec: describes a callable tool
- AgentResult: structured agent output
- BaseAgent: abstract base with tool execution loop
"""

from __future__ import annotations

import time
import uuid
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Callable, Awaitable

from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


@dataclass
class RunContext:
    """Shared context passed through an agent run."""
    session_id: uuid.UUID
    db: AsyncSession
    query: str = ""
    domain: str | None = None
    source_ids: list[uuid.UUID] = field(default_factory=list)
    params: dict = field(default_factory=dict)
    # Accumulate during run
    tokens_used: int = 0
    model_used: str = ""
    cost_usd: float = 0.0


@dataclass
class ToolSpec:
    """Describes a callable tool available to an agent."""
    id: str
    name: str
    description: str
    handler: Callable[..., Awaitable[dict]]

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
        }


@dataclass
class AgentResult:
    """Structured output from an agent run."""
    tool_id: str
    status: str  # succeeded | failed
    result: dict | None = None
    error_message: str | None = None
    model_used: str = ""
    tokens_used: int = 0
    cost_usd: float = 0.0
    duration_ms: int = 0


class BaseAgent(ABC):
    """
    Abstract base agent with tool registry and execution.

    Subclasses implement _register_tools() to populate self.tools.
    """

    def __init__(self) -> None:
        self.tools: dict[str, ToolSpec] = {}
        self._register_tools()

    @abstractmethod
    def _register_tools(self) -> None:
        """Register available tools for this agent."""
        ...

    def register_tool(self, spec: ToolSpec) -> None:
        self.tools[spec.id] = spec

    def list_tools(self) -> list[dict]:
        return [t.to_dict() for t in self.tools.values()]

    async def run(self, tool_id: str, ctx: RunContext) -> AgentResult:
        """Execute a specific tool within this agent."""
        start = time.monotonic()

        tool = self.tools.get(tool_id)
        if tool is None:
            return AgentResult(
                tool_id=tool_id,
                status="failed",
                error_message=f"Unknown tool: {tool_id}",
            )

        try:
            result = await tool.handler(ctx)
            elapsed_ms = int((time.monotonic() - start) * 1000)
            return AgentResult(
                tool_id=tool_id,
                status="succeeded",
                result=result,
                model_used=ctx.model_used,
                tokens_used=ctx.tokens_used,
                cost_usd=ctx.cost_usd,
                duration_ms=elapsed_ms,
            )
        except Exception as e:
            elapsed_ms = int((time.monotonic() - start) * 1000)
            message = str(e)
            upper = message.upper()
            if "RESOURCE_EXHAUSTED" in upper or "QUOTA" in upper or "429" in upper:
                logger.warning("Tool %s failed due to upstream limit/quota: %s", tool_id, message)
            else:
                logger.exception(f"Tool {tool_id} failed: {e}")
            return AgentResult(
                tool_id=tool_id,
                status="failed",
                error_message=str(e),
                model_used=ctx.model_used,
                tokens_used=ctx.tokens_used,
                cost_usd=ctx.cost_usd,
                duration_ms=elapsed_ms,
            )


def _track_usage(ctx: RunContext, usage: dict) -> None:
    """Accumulate usage metrics in the run context."""
    ctx.tokens_used += usage.get("total_tokens", 0)
    ctx.model_used = usage.get("model", ctx.model_used)
    # Rough cost estimation (gemini-2.0-flash pricing)
    prompt_tokens = usage.get("prompt_tokens", 0)
    completion_tokens = usage.get("completion_tokens", 0)
    ctx.cost_usd += (prompt_tokens * 0.075 + completion_tokens * 0.30) / 1_000_000
