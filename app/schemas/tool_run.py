"""Tool run request/response schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, ConfigDict


class ToolRunRequest(BaseModel):
    session_id: uuid.UUID
    query: str = Field(default="", max_length=5000)
    domain: str | None = None
    year_from: int | None = None
    year_to: int | None = None
    source_ids: list[uuid.UUID] | None = None
    params: dict[str, Any] = Field(default_factory=dict)


class ToolRunResponse(BaseModel):
    id: uuid.UUID
    session_id: uuid.UUID
    tool_id: str
    status: str
    result: dict[str, Any] | None = Field(default=None, validation_alias="result_payload")
    error_message: str | None = None
    model_used: str | None = None
    tokens_used: int = 0
    cost_usd: float = 0.0
    duration_ms: int = 0
    created_at: datetime
    completed_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)
