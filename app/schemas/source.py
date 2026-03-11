"""Source discovery and ingestion request/response schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class SourceSearchRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=1000)
    providers: list[Literal["openalex", "semantic_scholar", "crossref", "arxiv"]] | None = None
    limit: int = Field(default=20, ge=1, le=100)
    year_from: int | None = None
    year_to: int | None = None
    sort_by: Literal["relevance", "citations", "year"] = "relevance"


class SourceAddRequest(BaseModel):
    external_id: str
    provider: str
    doi: str | None = None
    title: str
    authors: list[str] = Field(default_factory=list)
    venue: str | None = None
    year: int | None = None
    abstract: str | None = None
    citations_count: int = 0
    relevance_score: float | None = None
    tags: list[str] = Field(default_factory=list)
    open_access_url: str | None = None


class PaperSearchResult(BaseModel):
    external_id: str
    provider: str
    doi: str | None = None
    title: str
    authors: str
    venue: str | None = None
    year: int | None = None
    abstract: str | None = None
    citations_count: int = 0
    relevance_score: float = 0.0
    tags: list[str] = Field(default_factory=list)
    open_access_url: str | None = None


class SourceResponse(BaseModel):
    id: uuid.UUID
    session_id: uuid.UUID
    external_id: str
    provider: str
    doi: str | None
    title: str
    authors: list[str]
    venue: str | None
    year: int | None
    abstract: str | None
    citations_count: int
    relevance_score: float | None
    tags: list[str]
    is_uploaded: bool
    open_access_url: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class SearchResponse(BaseModel):
    results: list[PaperSearchResult]
    total: int
    query: str
    providers_used: list[str]
