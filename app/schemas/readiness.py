"""Readiness and handoff schemas for playground workflows."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class ReadinessCheckResponse(BaseModel):
    id: uuid.UUID
    check_key: str
    label: str
    passed: bool
    auto_evaluated: bool
    notes: str | None = None

    model_config = {"from_attributes": True}


class ReadinessUpdateRequest(BaseModel):
    passed: bool
    notes: str | None = None


class ReadinessOverview(BaseModel):
    session_id: uuid.UUID
    score: float
    checks: list[ReadinessCheckResponse] = Field(default_factory=list)
    checks_completed: int
    checks_total: int
    blocking_issues: list[str] = Field(default_factory=list)


class HandoffRequest(BaseModel):
    target: Literal["writing", "reviewer", "memory"]
    idempotency_key: str | None = None


class HandoffResponse(BaseModel):
    context_packet_id: uuid.UUID
    session_id: uuid.UUID
    target: str
    version: int
    readiness_score: float
    created_at: datetime

    model_config = {"from_attributes": True}
