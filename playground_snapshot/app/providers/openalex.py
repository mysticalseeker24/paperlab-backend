"""
OpenAlex API adapter.

OpenAlex key: freemium model with $1/day free credit.
- Single entity lookups: unlimited
- List/filter: 10K/day free
- Search: 1K/day free

API docs: https://docs.openalex.org/
"""

from __future__ import annotations

import logging

import httpx

from app.config import get_settings
from app.core.cache import cache_get, cache_set, rate_limit_check
from app.providers.base import PaperRecord, PaperRef

logger = logging.getLogger(__name__)

BASE_URL = "https://api.openalex.org"
CACHE_TTL = 3600  # 1 hour


def _build_headers() -> dict[str, str]:
    settings = get_settings()
    headers = {"Accept": "application/json"}
    if settings.openalex_api_key:
        headers["api_key"] = settings.openalex_api_key
    if settings.openalex_email:
        headers["User-Agent"] = f"mailto:{settings.openalex_email}"
    return headers


def _parse_work(work: dict) -> PaperRecord:
    """Parse an OpenAlex work object into a PaperRecord."""
    authorships = work.get("authorships", [])
    authors = []
    for a in authorships:
        author_obj = a.get("author", {})
        name = author_obj.get("display_name", "")
        if name:
            authors.append(name)

    if len(authors) > 3:
        authors_display = f"{authors[0]} et al."
    elif authors:
        authors_display = ", ".join(authors)
    else:
        authors_display = "Unknown"

    # Extract venue
    primary_location = work.get("primary_location") or {}
    source = primary_location.get("source") or {}
    venue = source.get("display_name")

    # Extract tags from concepts
    concepts = work.get("concepts", [])
    tags = [c.get("display_name", "") for c in concepts[:5] if c.get("display_name")]

    # Open access URL
    oa = work.get("open_access", {})
    oa_url = oa.get("oa_url")
    if not oa_url:
        best_oa = work.get("best_oa_location") or {}
        oa_url = best_oa.get("pdf_url") or best_oa.get("landing_page_url")

    return PaperRecord(
        external_id=work.get("id", ""),
        provider="openalex",
        doi=work.get("doi"),
        title=work.get("display_name", work.get("title", "")),
        authors=authors,
        authors_display=authors_display,
        venue=venue,
        year=work.get("publication_year"),
        abstract=_reconstruct_abstract(work.get("abstract_inverted_index")),
        citations_count=work.get("cited_by_count", 0),
        tags=tags,
        open_access_url=oa_url,
        metadata={
            "type": work.get("type"),
            "is_oa": oa.get("is_oa", False),
            "openalex_id": work.get("id"),
        },
    )


def _reconstruct_abstract(inverted_index: dict | None) -> str | None:
    """Reconstruct abstract from OpenAlex inverted index format."""
    if not inverted_index:
        return None
    word_positions: list[tuple[int, str]] = []
    for word, positions in inverted_index.items():
        for pos in positions:
            word_positions.append((pos, word))
    word_positions.sort(key=lambda x: x[0])
    return " ".join(w for _, w in word_positions)


class OpenAlexProvider:
    provider_name = "openalex"

    async def search(
        self,
        query: str,
        *,
        limit: int = 20,
        year_from: int | None = None,
        year_to: int | None = None,
    ) -> list[PaperRecord]:
        settings = get_settings()
        if not await rate_limit_check("openalex", settings.openalex_rpm):
            logger.warning("OpenAlex rate limit exceeded")
            return []

        cache_key = f"openalex:search:{query}:{limit}:{year_from}:{year_to}"
        cached = await cache_get(cache_key)
        if cached:
            return [PaperRecord(**r) for r in cached]

        params: dict = {
            "search": query,
            "per_page": min(limit, 50),
            "sort": "relevance_score:desc",
            "select": "id,doi,display_name,title,authorships,publication_year,"
                      "cited_by_count,concepts,primary_location,open_access,"
                      "best_oa_location,abstract_inverted_index,type",
        }

        filters = []
        if year_from:
            filters.append(f"from_publication_date:{year_from}-01-01")
        if year_to:
            filters.append(f"to_publication_date:{year_to}-12-31")
        if filters:
            params["filter"] = ",".join(filters)

        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(
                    f"{BASE_URL}/works",
                    params=params,
                    headers=_build_headers(),
                )
                resp.raise_for_status()
                data = resp.json()

            results = [_parse_work(w) for w in data.get("results", [])]

            # Cache the results
            await cache_set(
                cache_key,
                [r.__dict__ for r in results],
                ttl_seconds=CACHE_TTL,
            )
            return results

        except httpx.HTTPStatusError as e:
            logger.error(f"OpenAlex search HTTP error: {e.response.status_code}")
            return []
        except Exception as e:
            logger.error(f"OpenAlex search failed: {e}")
            return []

    async def get_by_id(self, paper_id: str) -> PaperRecord | None:
        cache_key = f"openalex:work:{paper_id}"
        cached = await cache_get(cache_key)
        if cached:
            return PaperRecord(**cached)

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(
                    f"{BASE_URL}/works/{paper_id}",
                    headers=_build_headers(),
                )
                resp.raise_for_status()
                work = resp.json()

            record = _parse_work(work)
            await cache_set(cache_key, record.__dict__, ttl_seconds=CACHE_TTL * 6)
            return record

        except Exception as e:
            logger.error(f"OpenAlex get_by_id failed: {e}")
            return None

    async def get_references(self, paper_id: str, limit: int = 50) -> list[PaperRef]:
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(
                    f"{BASE_URL}/works",
                    params={
                        "filter": f"cites:{paper_id}",
                        "per_page": min(limit, 50),
                        "select": "id,doi,display_name,publication_year",
                    },
                    headers=_build_headers(),
                )
                resp.raise_for_status()
                data = resp.json()

            return [
                PaperRef(
                    external_id=w.get("id", ""),
                    provider="openalex",
                    title=w.get("display_name", ""),
                    doi=w.get("doi"),
                    year=w.get("publication_year"),
                )
                for w in data.get("results", [])
            ]
        except Exception as e:
            logger.error(f"OpenAlex get_references failed: {e}")
            return []

    async def get_citations(self, paper_id: str, limit: int = 50) -> list[PaperRef]:
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(
                    f"{BASE_URL}/works",
                    params={
                        "filter": f"cited_by:{paper_id}",
                        "per_page": min(limit, 50),
                        "select": "id,doi,display_name,publication_year",
                    },
                    headers=_build_headers(),
                )
                resp.raise_for_status()
                data = resp.json()

            return [
                PaperRef(
                    external_id=w.get("id", ""),
                    provider="openalex",
                    title=w.get("display_name", ""),
                    doi=w.get("doi"),
                    year=w.get("publication_year"),
                )
                for w in data.get("results", [])
            ]
        except Exception as e:
            logger.error(f"OpenAlex get_citations failed: {e}")
            return []
