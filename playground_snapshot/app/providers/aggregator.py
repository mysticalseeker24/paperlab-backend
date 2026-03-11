"""
Multi-provider aggregator — federated search with deduplication.

Queries multiple providers concurrently, deduplicates by DOI with
fuzzy title fallback, and returns merged results sorted by relevance.
"""

from __future__ import annotations

import asyncio
import logging
from difflib import SequenceMatcher

from app.providers.base import PaperRecord
from app.providers.openalex import OpenAlexProvider
from app.providers.semantic_scholar import SemanticScholarProvider
from app.providers.crossref import CrossrefProvider
from app.providers.arxiv import ArxivProvider

logger = logging.getLogger(__name__)

# Singleton provider instances
_openalex = OpenAlexProvider()
_semantic_scholar = SemanticScholarProvider()
_crossref = CrossrefProvider()
_arxiv = ArxivProvider()

PROVIDER_MAP = {
    "openalex": _openalex,
    "semantic_scholar": _semantic_scholar,
    "crossref": _crossref,
    "arxiv": _arxiv,
}

# Default query order: OpenAlex first (best free throughput), then S2, Crossref, arXiv
DEFAULT_PROVIDERS = ["openalex", "semantic_scholar", "crossref", "arxiv"]


def _title_similarity(a: str, b: str) -> float:
    """Fuzzy title similarity using SequenceMatcher."""
    return SequenceMatcher(None, a.lower().strip(), b.lower().strip()).ratio()


def _deduplicate(papers: list[PaperRecord]) -> list[PaperRecord]:
    """
    Deduplicate by DOI (exact match) then by fuzzy title (>0.85 similarity).
    When merging, prefer the record with more metadata.
    """
    seen_dois: dict[str, PaperRecord] = {}
    seen_titles: list[PaperRecord] = []

    for paper in papers:
        # DOI-based dedup
        if paper.doi:
            normalized_doi = paper.doi.lower().strip()
            if normalized_doi in seen_dois:
                existing = seen_dois[normalized_doi]
                # Merge: keep the one with more info
                if (paper.abstract and not existing.abstract) or \
                   (paper.citations_count > existing.citations_count):
                    seen_dois[normalized_doi] = _merge_records(existing, paper)
                continue
            seen_dois[normalized_doi] = paper
        else:
            # Fuzzy title dedup
            matched = False
            for i, existing in enumerate(seen_titles):
                if _title_similarity(paper.title, existing.title) > 0.85:
                    seen_titles[i] = _merge_records(existing, paper)
                    matched = True
                    break
            if not matched:
                seen_titles.append(paper)

    all_papers = list(seen_dois.values()) + seen_titles
    return all_papers


def _merge_records(existing: PaperRecord, new: PaperRecord) -> PaperRecord:
    """Merge two records, preferring more complete data."""
    return PaperRecord(
        external_id=existing.external_id,
        provider=existing.provider,
        doi=existing.doi or new.doi,
        title=existing.title if len(existing.title) >= len(new.title) else new.title,
        authors=existing.authors if existing.authors else new.authors,
        authors_display=existing.authors_display if existing.authors_display != "Unknown" else new.authors_display,
        venue=existing.venue or new.venue,
        year=existing.year or new.year,
        abstract=existing.abstract or new.abstract,
        citations_count=max(existing.citations_count, new.citations_count),
        relevance_score=max(existing.relevance_score, new.relevance_score),
        tags=list(set(existing.tags + new.tags))[:10],
        open_access_url=existing.open_access_url or new.open_access_url,
        metadata={**new.metadata, **existing.metadata},
    )


async def search_papers(
    query: str,
    *,
    providers: list[str] | None = None,
    limit: int = 20,
    year_from: int | None = None,
    year_to: int | None = None,
    sort_by: str = "relevance",
) -> tuple[list[PaperRecord], list[str]]:
    """
    Federated search across multiple providers.

    Returns:
        (deduplicated_results, providers_actually_used)
    """
    provider_names = providers or DEFAULT_PROVIDERS
    provider_instances = [
        PROVIDER_MAP[p] for p in provider_names if p in PROVIDER_MAP
    ]

    if not provider_instances:
        provider_instances = [PROVIDER_MAP[p] for p in DEFAULT_PROVIDERS]

    # Query all providers concurrently
    tasks = [
        provider.search(
            query,
            limit=limit,
            year_from=year_from,
            year_to=year_to,
        )
        for provider in provider_instances
    ]

    results_per_provider = await asyncio.gather(*tasks, return_exceptions=True)

    all_papers: list[PaperRecord] = []
    used_providers: list[str] = []

    for provider, result in zip(provider_instances, results_per_provider):
        if isinstance(result, Exception):
            logger.error(f"Provider {provider.provider_name} failed: {result}")
            continue
        if result:
            all_papers.extend(result)
            used_providers.append(provider.provider_name)

    # Deduplicate
    deduped = _deduplicate(all_papers)

    # Sort
    if sort_by == "citations":
        deduped.sort(key=lambda p: p.citations_count, reverse=True)
    elif sort_by == "year":
        deduped.sort(key=lambda p: p.year or 0, reverse=True)
    else:
        # Relevance: composite score = normalized citations + recency bonus
        max_cites = max((p.citations_count for p in deduped), default=1) or 1
        for p in deduped:
            cite_score = p.citations_count / max_cites
            recency = ((p.year or 2020) - 2015) / 11  # Favor recent papers
            p.relevance_score = round(min(cite_score * 0.6 + recency * 0.4, 1.0) * 100, 1)
        deduped.sort(key=lambda p: p.relevance_score, reverse=True)

    return deduped[:limit], used_providers


def get_provider(name: str):
    """Get a single provider instance by name."""
    return PROVIDER_MAP.get(name)
