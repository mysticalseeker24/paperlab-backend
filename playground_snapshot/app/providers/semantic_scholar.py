"""
Semantic Scholar API adapter.

214M papers, 2.49B citations, 79M authors.
Rate limit: 1 RPS with API key (introductory).
Public endpoints available without key.

API docs: https://api.semanticscholar.org/api-docs/
"""

from __future__ import annotations

import logging

import httpx

from app.config import get_settings
from app.core.cache import cache_get, cache_set, rate_limit_check
from app.providers.base import PaperRecord, PaperRef

logger = logging.getLogger(__name__)

BASE_URL = "https://api.semanticscholar.org/graph/v1"
CACHE_TTL = 3600


def _build_headers() -> dict[str, str]:
    settings = get_settings()
    headers = {"Accept": "application/json"}
    if settings.semantic_scholar_api_key:
        headers["x-api-key"] = settings.semantic_scholar_api_key
    return headers


PAPER_FIELDS = (
    "paperId,externalIds,title,abstract,year,venue,citationCount,"
    "influentialCitationCount,authors,publicationTypes,openAccessPdf,"
    "fieldsOfStudy,s2FieldsOfStudy"
)


def _parse_paper(paper: dict) -> PaperRecord:
    """Parse an S2 paper object into a PaperRecord."""
    authors_raw = paper.get("authors", [])
    authors = [a.get("name", "") for a in authors_raw if a.get("name")]

    if len(authors) > 3:
        authors_display = f"{authors[0]} et al."
    elif authors:
        authors_display = ", ".join(authors)
    else:
        authors_display = "Unknown"

    external_ids = paper.get("externalIds") or {}
    doi = external_ids.get("DOI")

    fields = paper.get("s2FieldsOfStudy", []) or paper.get("fieldsOfStudy", [])
    tags = []
    for f in (fields or [])[:5]:
        if isinstance(f, dict):
            tags.append(f.get("category", ""))
        elif isinstance(f, str):
            tags.append(f)

    oa_pdf = paper.get("openAccessPdf") or {}

    return PaperRecord(
        external_id=paper.get("paperId", ""),
        provider="semantic_scholar",
        doi=doi,
        title=paper.get("title", ""),
        authors=authors,
        authors_display=authors_display,
        venue=paper.get("venue") or None,
        year=paper.get("year"),
        abstract=paper.get("abstract"),
        citations_count=paper.get("citationCount", 0),
        tags=[t for t in tags if t],
        open_access_url=oa_pdf.get("url"),
        metadata={
            "s2_id": paper.get("paperId"),
            "influential_citations": paper.get("influentialCitationCount", 0),
            "publication_types": paper.get("publicationTypes", []),
        },
    )


class SemanticScholarProvider:
    provider_name = "semantic_scholar"

    async def search(
        self,
        query: str,
        *,
        limit: int = 20,
        year_from: int | None = None,
        year_to: int | None = None,
    ) -> list[PaperRecord]:
        settings = get_settings()
        if not await rate_limit_check("semantic_scholar", settings.semantic_scholar_rpm):
            logger.warning("Semantic Scholar rate limit exceeded")
            return []

        cache_key = f"s2:search:{query}:{limit}:{year_from}:{year_to}"
        cached = await cache_get(cache_key)
        if cached:
            return [PaperRecord(**r) for r in cached]

        params: dict = {
            "query": query,
            "limit": min(limit, 100),
            "fields": PAPER_FIELDS,
        }

        if year_from or year_to:
            year_range = f"{year_from or ''}-{year_to or ''}"
            params["year"] = year_range

        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(
                    f"{BASE_URL}/paper/search",
                    params=params,
                    headers=_build_headers(),
                )
                resp.raise_for_status()
                data = resp.json()

            papers = data.get("data", [])
            results = [_parse_paper(p) for p in papers]

            await cache_set(
                cache_key,
                [r.__dict__ for r in results],
                ttl_seconds=CACHE_TTL,
            )
            return results

        except httpx.HTTPStatusError as e:
            status = e.response.status_code
            if status == 429:
                logger.warning("S2 search rate-limited (429); provider temporarily unavailable")
            else:
                logger.error(f"S2 search HTTP error: {status}")
            return []
        except Exception as e:
            logger.error(f"S2 search failed: {e}")
            return []

    async def get_by_id(self, paper_id: str) -> PaperRecord | None:
        cache_key = f"s2:paper:{paper_id}"
        cached = await cache_get(cache_key)
        if cached:
            return PaperRecord(**cached)

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(
                    f"{BASE_URL}/paper/{paper_id}",
                    params={"fields": PAPER_FIELDS},
                    headers=_build_headers(),
                )
                resp.raise_for_status()
                paper = resp.json()

            record = _parse_paper(paper)
            await cache_set(cache_key, record.__dict__, ttl_seconds=CACHE_TTL * 6)
            return record

        except Exception as e:
            logger.error(f"S2 get_by_id failed: {e}")
            return None

    async def get_references(self, paper_id: str, limit: int = 50) -> list[PaperRef]:
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(
                    f"{BASE_URL}/paper/{paper_id}/references",
                    params={
                        "fields": "paperId,title,externalIds,year",
                        "limit": min(limit, 100),
                    },
                    headers=_build_headers(),
                )
                resp.raise_for_status()
                data = resp.json()

            refs = []
            for item in data.get("data", []):
                cited = item.get("citedPaper", {})
                if not cited or not cited.get("paperId"):
                    continue
                ext_ids = cited.get("externalIds") or {}
                refs.append(PaperRef(
                    external_id=cited["paperId"],
                    provider="semantic_scholar",
                    title=cited.get("title", ""),
                    doi=ext_ids.get("DOI"),
                    year=cited.get("year"),
                ))
            return refs

        except Exception as e:
            logger.error(f"S2 get_references failed: {e}")
            return []

    async def get_citations(self, paper_id: str, limit: int = 50) -> list[PaperRef]:
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(
                    f"{BASE_URL}/paper/{paper_id}/citations",
                    params={
                        "fields": "paperId,title,externalIds,year",
                        "limit": min(limit, 100),
                    },
                    headers=_build_headers(),
                )
                resp.raise_for_status()
                data = resp.json()

            refs = []
            for item in data.get("data", []):
                citing = item.get("citingPaper", {})
                if not citing or not citing.get("paperId"):
                    continue
                ext_ids = citing.get("externalIds") or {}
                refs.append(PaperRef(
                    external_id=citing["paperId"],
                    provider="semantic_scholar",
                    title=citing.get("title", ""),
                    doi=ext_ids.get("DOI"),
                    year=citing.get("year"),
                ))
            return refs

        except Exception as e:
            logger.error(f"S2 get_citations failed: {e}")
            return []
