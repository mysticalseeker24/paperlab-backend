"""Chat request/response schemas for playground workflows."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class ChatSendRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=5000)
    source_ids: list[uuid.UUID] | None = None


class CitationSpan(BaseModel):
    source_id: uuid.UUID
    chunk_id: str | None = None
    text: str
    relevance: float = 0.0


class ChatMessageResponse(BaseModel):
    id: uuid.UUID
    session_id: uuid.UUID
    role: str
    content: str
    citations: list[CitationSpan] = Field(default_factory=list)
    model: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class ChatStreamEvent(BaseModel):
    event: str  # token | citation | done | error
    data: str | dict[str, Any]
