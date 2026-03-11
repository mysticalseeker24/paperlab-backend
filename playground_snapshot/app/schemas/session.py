"""Session request/response schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


# ── Requests ──


class SessionCreate(BaseModel):
    title: str = "Untitled Session"
    idea_raw: str | None = None
    user_id: str = "default-user"
    project_id: str | None = None


class SessionUpdate(BaseModel):
    title: str | None = None
    idea_raw: str | None = None


class StageUpdate(BaseModel):
    stage: Literal["ideate", "discover", "chat", "ready", "handoff"]


class IdeaRefineRequest(BaseModel):
    idea_text: str = Field(..., min_length=10, max_length=5000)
    domain: str | None = None
    target_venue: str | None = None
    paper_type: Literal["empirical", "survey", "theoretical", "systems"] | None = None


# ── Responses ──


class SessionResponse(BaseModel):
    id: uuid.UUID
    user_id: str
    project_id: str | None
    title: str
    idea_raw: str | None
    idea_refined: str | None
    stage: str
    created_at: datetime
    updated_at: datetime
    source_count: int = 0
    idea_count: int = 0
    readiness_score: float = 0.0

    model_config = {"from_attributes": True}


class IdeaRefineResponse(BaseModel):
    refined_statement: str
    hypotheses: list[HypothesisItem]
    novelty_risk: str
    recommended_tools: list[str]
    domain: str | None = None


class HypothesisItem(BaseModel):
    id: str
    text: str
    testability: float = Field(ge=0.0, le=1.0)
    risk_level: Literal["low", "medium", "high"]


# Rebuild model to resolve forward ref
IdeaRefineResponse.model_rebuild()


class ProgressResponse(BaseModel):
    session_id: uuid.UUID
    stage: str
    sources_count: int
    ideas_count: int
    messages_count: int
    tool_runs_count: int
    readiness_score: float
    checks_completed: int
    checks_total: int
