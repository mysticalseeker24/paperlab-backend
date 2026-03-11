"""
Crossref REST API adapter.

Free public API. Prefer filter-based queries over DOI-by-DOI loops.
Cursor pagination (cursor=*), cursors expire after 5 minutes.
Max 1000 rows per page. Cache results aggressively.

API docs: https://api.crossref.org/swagger-ui/index.html
"""

from __future__ import annotations

import logging

import httpx

from app.config import get_settings
from app.core.cache import cache_get, cache_set, rate_limit_check
from app.providers.base import PaperRecord, PaperRef

logger = logging.getLogger(__name__)

BASE_URL = "https://api.crossref.org"
CACHE_TTL = 3600


def _build_headers() -> dict[str, str]:
    settings = get_settings()
    headers = {"Accept": "application/json"}
    if settings.crossref_email:
        headers["User-Agent"] = f"PaperLabs/1.0 (mailto:{settings.crossref_email})"
    return headers


def _parse_item(item: dict) -> PaperRecord:
    """Parse a Crossref work item into a PaperRecord."""
    authors_raw = item.get("author", [])
    authors = []
    for a in authors_raw:
        given = a.get("given", "")
        family = a.get("family", "")
        name = f"{given} {family}".strip()
        if name:
            authors.append(name)

    if len(authors) > 3:
        authors_display = f"{authors[0]} et al."
    elif authors:
        authors_display = ", ".join(authors)
    else:
        authors_display = "Unknown"

    title_list = item.get("title", [])
    title = title_list[0] if title_list else ""

    venue_list = item.get("container-title", [])
    venue = venue_list[0] if venue_list else None

    # Year from published-print or published-online
    year = None
    for date_field in ["published-print", "published-online", "created"]:
        date_parts = (item.get(date_field) or {}).get("date-parts", [[]])
        if date_parts and date_parts[0] and date_parts[0][0]:
            year = date_parts[0][0]
            break

    subjects = item.get("subject", [])[:5]

    doi = item.get("DOI", "")

    return PaperRecord(
        external_id=doi,
        provider="crossref",
        doi=doi,
        title=title,
        authors=authors,
        authors_display=authors_display,
        venue=venue,
        year=year,
        abstract=_clean_abstract(item.get("abstract")),
        citations_count=item.get("is-referenced-by-count", 0),
        tags=subjects,
        open_access_url=None,
        metadata={
            "type": item.get("type"),
            "publisher": item.get("publisher"),
            "issn": item.get("ISSN", []),
        },
    )


def _clean_abstract(raw: str | None) -> str | None:
    if not raw:
        return None
    # Crossref abstracts may contain JATS XML tags
    import re
    cleaned = re.sub(r"<[^>]+>", "", raw)
    return cleaned.strip()


class CrossrefProvider:
    provider_name = "crossref"

    async def search(
        self,
        query: str,
        *,
        limit: int = 20,
        year_from: int | None = None,
        year_to: int | None = None,
    ) -> list[PaperRecord]:
        settings = get_settings()
        if not await rate_limit_check("crossref", settings.crossref_rpm):
            logger.warning("Crossref rate limit exceeded")
            return []

        cache_key = f"crossref:search:{query}:{limit}:{year_from}:{year_to}"
        cached = await cache_get(cache_key)
        if cached:
            return [PaperRecord(**r) for r in cached]

        params: dict = {
            "query": query,
            "rows": min(limit, 100),
            "select": "DOI,title,author,abstract,container-title,"
                      "published-print,published-online,created,"
                      "is-referenced-by-count,subject,type,publisher,ISSN",
            "sort": "relevance",
            "order": "desc",
        }

        filters = []
        if year_from:
            filters.append(f"from-pub-date:{year_from}")
        if year_to:
            filters.append(f"until-pub-date:{year_to}")
        if filters:
            params["filter"] = ",".join(filters)

        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await client.get(
                    f"{BASE_URL}/works",
                    params=params,
                    headers=_build_headers(),
                )
                resp.raise_for_status()
                data = resp.json()

            items = data.get("message", {}).get("items", [])
            results = [_parse_item(item) for item in items]

            await cache_set(
                cache_key,
                [r.__dict__ for r in results],
                ttl_seconds=CACHE_TTL,
            )
            return results

        except httpx.HTTPStatusError as e:
            logger.error(f"Crossref search HTTP error: {e.response.status_code}")
            return []
        except Exception as e:
            logger.error(f"Crossref search failed: {e}")
            return []

    async def get_by_id(self, paper_id: str) -> PaperRecord | None:
        """Get paper by DOI."""
        cache_key = f"crossref:doi:{paper_id}"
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
                data = resp.json()

            item = data.get("message", {})
            record = _parse_item(item)
            await cache_set(cache_key, record.__dict__, ttl_seconds=CACHE_TTL * 6)
            return record

        except Exception as e:
            logger.error(f"Crossref get_by_id failed: {e}")
            return None

    async def get_references(self, paper_id: str, limit: int = 50) -> list[PaperRef]:
        """Get references for a DOI."""
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(
                    f"{BASE_URL}/works/{paper_id}",
                    headers=_build_headers(),
                )
                resp.raise_for_status()
                data = resp.json()

            refs_raw = data.get("message", {}).get("reference", [])
            refs = []
            for r in refs_raw[:limit]:
                doi = r.get("DOI", "")
                refs.append(PaperRef(
                    external_id=doi or r.get("key", ""),
                    provider="crossref",
                    title=r.get("article-title", r.get("unstructured", "")),
                    doi=doi or None,
                    year=int(r["year"]) if r.get("year") else None,
                ))
            return refs

        except Exception as e:
            logger.error(f"Crossref get_references failed: {e}")
            return []

    async def get_citations(self, paper_id: str, limit: int = 50) -> list[PaperRef]:
        """Crossref doesn't have a direct citations endpoint — return empty."""
        return []
