"""
arXiv API adapter.

Rate limit: Max 1 request every 3 seconds, single connection.
Metadata is CC0 public domain. No PDF redistribution without license.

API docs: https://info.arxiv.org/help/api/index.html
"""

from __future__ import annotations

import asyncio
import logging
import xml.etree.ElementTree as ET

import httpx

from app.core.cache import cache_get, cache_set, rate_limit_check
from app.config import get_settings
from app.providers.base import PaperRecord, PaperRef

logger = logging.getLogger(__name__)

BASE_URL = "https://export.arxiv.org/api/query"
CACHE_TTL = 3600
NS = {"atom": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}

# Enforce arXiv's 3-second minimum gap between requests
_last_request_time = 0.0


async def _throttle():
    global _last_request_time
    now = asyncio.get_event_loop().time()
    elapsed = now - _last_request_time
    if elapsed < 3.0:
        await asyncio.sleep(3.0 - elapsed)
    _last_request_time = asyncio.get_event_loop().time()


def _parse_entry(entry: ET.Element) -> PaperRecord:
    """Parse an arXiv Atom entry into a PaperRecord."""

    def _text(tag: str, ns: str = "atom") -> str:
        el = entry.find(f"{ns}:{tag}", NS) if ns else entry.find(tag)
        return el.text.strip() if el is not None and el.text else ""

    title = _text("title").replace("\n", " ")

    authors = []
    for author_el in entry.findall("atom:author", NS):
        name_el = author_el.find("atom:name", NS)
        if name_el is not None and name_el.text:
            authors.append(name_el.text.strip())

    if len(authors) > 3:
        authors_display = f"{authors[0]} et al."
    elif authors:
        authors_display = ", ".join(authors)
    else:
        authors_display = "Unknown"

    # Extract arXiv ID from the entry id URL
    entry_id = _text("id")
    arxiv_id = entry_id.split("/abs/")[-1] if "/abs/" in entry_id else entry_id

    # Abstract
    summary = _text("summary").replace("\n", " ").strip()

    # Year from published date
    published = _text("published")
    year = int(published[:4]) if published and len(published) >= 4 else None

    # Tags from categories
    categories = entry.findall("atom:category", NS)
    tags = [c.get("term", "") for c in categories if c.get("term")][:5]

    # PDF link
    pdf_url = None
    for link in entry.findall("atom:link", NS):
        if link.get("title") == "pdf":
            pdf_url = link.get("href")
            break

    # DOI if available
    doi_el = entry.find("arxiv:doi", NS)
    doi = doi_el.text.strip() if doi_el is not None and doi_el.text else None

    return PaperRecord(
        external_id=arxiv_id,
        provider="arxiv",
        doi=doi,
        title=title,
        authors=authors,
        authors_display=authors_display,
        venue="arXiv",
        year=year,
        abstract=summary if summary else None,
        citations_count=0,  # arXiv doesn't provide citation counts
        tags=tags,
        open_access_url=pdf_url,
        metadata={
            "arxiv_id": arxiv_id,
            "primary_category": tags[0] if tags else None,
        },
    )


class ArxivProvider:
    provider_name = "arxiv"

    async def search(
        self,
        query: str,
        *,
        limit: int = 20,
        year_from: int | None = None,
        year_to: int | None = None,
    ) -> list[PaperRecord]:
        settings = get_settings()
        if not await rate_limit_check("arxiv", settings.arxiv_rpm):
            logger.warning("arXiv rate limit exceeded")
            return []

        cache_key = f"arxiv:search:{query}:{limit}:{year_from}:{year_to}"
        cached = await cache_get(cache_key)
        if cached:
            return [PaperRecord(**r) for r in cached]

        await _throttle()

        search_query = f"all:{query}"

        params: dict = {
            "search_query": search_query,
            "start": 0,
            "max_results": min(limit, 50),
            "sortBy": "relevance",
            "sortOrder": "descending",
        }

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.get(BASE_URL, params=params)
                resp.raise_for_status()

            root = ET.fromstring(resp.text)
            entries = root.findall("atom:entry", NS)

            results = []
            for entry in entries:
                paper = _parse_entry(entry)
                # Filter by year if specified
                if year_from and paper.year and paper.year < year_from:
                    continue
                if year_to and paper.year and paper.year > year_to:
                    continue
                results.append(paper)

            await cache_set(
                cache_key,
                [r.__dict__ for r in results],
                ttl_seconds=CACHE_TTL,
            )
            return results

        except httpx.HTTPStatusError as e:
            logger.error(f"arXiv search HTTP error: {e.response.status_code}")
            return []
        except Exception as e:
            logger.error(f"arXiv search failed: {e}")
            return []

    async def get_by_id(self, paper_id: str) -> PaperRecord | None:
        cache_key = f"arxiv:paper:{paper_id}"
        cached = await cache_get(cache_key)
        if cached:
            return PaperRecord(**cached)

        await _throttle()

        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(
                    BASE_URL,
                    params={"id_list": paper_id, "max_results": 1},
                )
                resp.raise_for_status()

            root = ET.fromstring(resp.text)
            entries = root.findall("atom:entry", NS)

            if not entries:
                return None

            record = _parse_entry(entries[0])
            await cache_set(cache_key, record.__dict__, ttl_seconds=CACHE_TTL * 6)
            return record

        except Exception as e:
            logger.error(f"arXiv get_by_id failed: {e}")
            return None

    async def get_references(self, paper_id: str, limit: int = 50) -> list[PaperRef]:
        """arXiv API doesn't provide reference data."""
        return []

    async def get_citations(self, paper_id: str, limit: int = 50) -> list[PaperRef]:
        """arXiv API doesn't provide citation data."""
        return []
