"""
Base protocol for all literature API providers.

Every provider adapter must implement this contract.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable


@dataclass
class PaperRecord:
    """Normalized paper record returned by all providers."""
    external_id: str
    provider: str
    doi: str | None = None
    title: str = ""
    authors: list[str] = field(default_factory=list)
    authors_display: str = ""  # "Vaswani et al."
    venue: str | None = None
    year: int | None = None
    abstract: str | None = None
    citations_count: int = 0
    relevance_score: float = 0.0
    tags: list[str] = field(default_factory=list)
    open_access_url: str | None = None
    metadata: dict = field(default_factory=dict)


@dataclass
class PaperRef:
    """Minimal reference/citation link."""
    external_id: str
    provider: str
    title: str = ""
    doi: str | None = None
    year: int | None = None


@runtime_checkable
class PaperProvider(Protocol):
    """Contract for all literature API adapters."""

    provider_name: str

    async def search(
        self,
        query: str,
        *,
        limit: int = 20,
        year_from: int | None = None,
        year_to: int | None = None,
    ) -> list[PaperRecord]: ...

    async def get_by_id(self, paper_id: str) -> PaperRecord | None: ...

    async def get_references(self, paper_id: str, limit: int = 50) -> list[PaperRef]: ...

    async def get_citations(self, paper_id: str, limit: int = 50) -> list[PaperRef]: ...
