"""Lightweight multi-provider discovery service for staged playground search."""

from __future__ import annotations

import asyncio
import xml.etree.ElementTree as ET
from difflib import SequenceMatcher
from typing import Any

import httpx

from app.config import CROSSREF_EMAIL, OPENALEX_API_KEY, OPENALEX_EMAIL, SEMANTIC_SCHOLAR_API_KEY
from app.schemas.source import PaperSearchResult, SearchResponse, SourceSearchRequest


def _authors_display(authors: list[str]) -> str:
    if not authors:
        return "Unknown"
    if len(authors) == 1:
        return authors[0]
    return f"{authors[0]} et al."


def _safe_year(value: Any) -> int | None:
    try:
        if value is None:
            return None
        return int(value)
    except Exception:
        return None


def _title_sim(a: str, b: str) -> float:
    return SequenceMatcher(None, (a or "").lower().strip(), (b or "").lower().strip()).ratio()


def _dedupe(results: list[PaperSearchResult]) -> list[PaperSearchResult]:
    by_doi: dict[str, PaperSearchResult] = {}
    out: list[PaperSearchResult] = []

    for item in results:
        doi = (item.doi or "").strip().lower()
        if doi:
            prev = by_doi.get(doi)
            if prev is None:
                by_doi[doi] = item
            else:
                if (item.citations_count or 0) > (prev.citations_count or 0):
                    by_doi[doi] = item
            continue

        matched = False
        for existing in out:
            if _title_sim(existing.title, item.title) > 0.9:
                matched = True
                break
        if not matched:
            out.append(item)

    out.extend(by_doi.values())
    return out


async def _search_openalex(query: str, limit: int, year_from: int | None, year_to: int | None) -> list[PaperSearchResult]:
    params: dict[str, Any] = {
        "search": query,
        "per_page": min(limit, 50),
        "sort": "relevance_score:desc",
        "select": "id,doi,display_name,authorships,publication_year,cited_by_count,abstract_inverted_index,primary_location,best_oa_location",
    }
    filters: list[str] = []
    if year_from:
        filters.append(f"from_publication_date:{year_from}-01-01")
    if year_to:
        filters.append(f"to_publication_date:{year_to}-12-31")
    if filters:
        params["filter"] = ",".join(filters)

    headers: dict[str, str] = {"Accept": "application/json"}
    if OPENALEX_API_KEY:
        headers["api_key"] = OPENALEX_API_KEY
    if OPENALEX_EMAIL:
        headers["User-Agent"] = f"mailto:{OPENALEX_EMAIL}"

    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get("https://api.openalex.org/works", params=params, headers=headers)
        resp.raise_for_status()
        data = resp.json().get("results", [])

    results: list[PaperSearchResult] = []
    for w in data:
        authors = []
        for a in w.get("authorships", [])[:4]:
            name = ((a.get("author") or {}).get("display_name") or "").strip()
            if name:
                authors.append(name)

        oa = w.get("best_oa_location") or {}
        abstract = None
        inv = w.get("abstract_inverted_index")
        if isinstance(inv, dict) and inv:
            tokens: list[tuple[int, str]] = []
            for term, positions in inv.items():
                for pos in positions:
                    tokens.append((int(pos), term))
            tokens.sort(key=lambda x: x[0])
            abstract = " ".join(term for _, term in tokens)[:4000]

        results.append(
            PaperSearchResult(
                external_id=str(w.get("id", "")),
                provider="openalex",
                doi=w.get("doi"),
                title=w.get("display_name") or "Untitled",
                authors=_authors_display(authors),
                venue=((w.get("primary_location") or {}).get("source") or {}).get("display_name"),
                year=_safe_year(w.get("publication_year")),
                abstract=abstract,
                citations_count=int(w.get("cited_by_count") or 0),
                relevance_score=0.0,
                tags=[],
                open_access_url=oa.get("pdf_url") or oa.get("landing_page_url"),
            )
        )
    return results


async def _search_semantic_scholar(query: str, limit: int, year_from: int | None, year_to: int | None) -> list[PaperSearchResult]:
    params: dict[str, Any] = {
        "query": query,
        "limit": min(limit, 50),
        "fields": "paperId,externalIds,title,abstract,year,venue,citationCount,authors,openAccessPdf,fieldsOfStudy",
    }
    if year_from or year_to:
        params["year"] = f"{year_from or ''}-{year_to or ''}"

    headers = {"Accept": "application/json"}
    if SEMANTIC_SCHOLAR_API_KEY:
        headers["x-api-key"] = SEMANTIC_SCHOLAR_API_KEY

    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get("https://api.semanticscholar.org/graph/v1/paper/search", params=params, headers=headers)
        resp.raise_for_status()
        data = resp.json().get("data", [])

    out: list[PaperSearchResult] = []
    for p in data:
        authors = [a.get("name", "") for a in p.get("authors", []) if a.get("name")]
        ext = p.get("externalIds") or {}
        out.append(
            PaperSearchResult(
                external_id=str(p.get("paperId", "")),
                provider="semantic_scholar",
                doi=ext.get("DOI"),
                title=p.get("title") or "Untitled",
                authors=_authors_display(authors),
                venue=p.get("venue"),
                year=_safe_year(p.get("year")),
                abstract=p.get("abstract"),
                citations_count=int(p.get("citationCount") or 0),
                relevance_score=0.0,
                tags=[t for t in (p.get("fieldsOfStudy") or [])[:5] if isinstance(t, str)],
                open_access_url=(p.get("openAccessPdf") or {}).get("url"),
            )
        )
    return out


async def _search_crossref(query: str, limit: int, year_from: int | None, year_to: int | None) -> list[PaperSearchResult]:
    params: dict[str, Any] = {
        "query": query,
        "rows": min(limit, 50),
        "select": "DOI,title,author,container-title,published-print,published-online,created,abstract,is-referenced-by-count,subject",
        "sort": "relevance",
        "order": "desc",
    }
    filters: list[str] = []
    if year_from:
        filters.append(f"from-pub-date:{year_from}")
    if year_to:
        filters.append(f"until-pub-date:{year_to}")
    if filters:
        params["filter"] = ",".join(filters)

    headers = {"Accept": "application/json"}
    if CROSSREF_EMAIL:
        headers["User-Agent"] = f"mailto:{CROSSREF_EMAIL}"

    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.get("https://api.crossref.org/works", params=params, headers=headers)
        resp.raise_for_status()
        items = (resp.json().get("message") or {}).get("items", [])

    out: list[PaperSearchResult] = []
    for item in items:
        author_objs = item.get("author", [])
        names = []
        for a in author_objs[:4]:
            full = f"{a.get('given', '')} {a.get('family', '')}".strip()
            if full:
                names.append(full)

        year = None
        for key in ("published-print", "published-online", "created"):
            date_parts = ((item.get(key) or {}).get("date-parts") or [[]])[0]
            if date_parts:
                year = _safe_year(date_parts[0])
                if year:
                    break

        title = ((item.get("title") or ["Untitled"])[0])
        venue = ((item.get("container-title") or [None])[0])
        abstract = item.get("abstract")
        if isinstance(abstract, str):
            abstract = abstract.replace("<jats:p>", "").replace("</jats:p>", "")

        out.append(
            PaperSearchResult(
                external_id=item.get("DOI") or title,
                provider="crossref",
                doi=item.get("DOI"),
                title=title,
                authors=_authors_display(names),
                venue=venue,
                year=year,
                abstract=abstract,
                citations_count=int(item.get("is-referenced-by-count") or 0),
                relevance_score=0.0,
                tags=[s for s in (item.get("subject") or [])[:5] if isinstance(s, str)],
                open_access_url=None,
            )
        )
    return out


async def _search_arxiv(query: str, limit: int, year_from: int | None, year_to: int | None) -> list[PaperSearchResult]:
    params = {
        "search_query": f"all:{query}",
        "start": 0,
        "max_results": min(limit, 30),
    }
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.get("http://export.arxiv.org/api/query", params=params)
        resp.raise_for_status()
        xml_text = resp.text

    root = ET.fromstring(xml_text)
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    entries = root.findall("atom:entry", ns)

    out: list[PaperSearchResult] = []
    for e in entries:
        title = (e.findtext("atom:title", default="", namespaces=ns) or "").strip()
        summary = (e.findtext("atom:summary", default="", namespaces=ns) or "").strip()
        entry_id = (e.findtext("atom:id", default="", namespaces=ns) or "").strip()
        published = (e.findtext("atom:published", default="", namespaces=ns) or "")
        year = _safe_year(published[:4]) if published else None
        if year_from and year and year < year_from:
            continue
        if year_to and year and year > year_to:
            continue

        author_nodes = e.findall("atom:author", ns)
        authors = []
        for a in author_nodes[:4]:
            name = (a.findtext("atom:name", default="", namespaces=ns) or "").strip()
            if name:
                authors.append(name)

        pdf_url = None
        for link in e.findall("atom:link", ns):
            if link.attrib.get("type") == "application/pdf":
                pdf_url = link.attrib.get("href")
                break

        out.append(
            PaperSearchResult(
                external_id=entry_id,
                provider="arxiv",
                doi=None,
                title=title or "Untitled",
                authors=_authors_display(authors),
                venue="arXiv",
                year=year,
                abstract=summary,
                citations_count=0,
                relevance_score=0.0,
                tags=["arxiv"],
                open_access_url=pdf_url,
            )
        )
    return out


async def search_sources(body: SourceSearchRequest) -> SearchResponse:
    providers = body.providers or ["openalex", "semantic_scholar", "crossref", "arxiv"]
    provider_tasks: list[tuple[str, asyncio.Task[list[PaperSearchResult]]]] = []

    for provider in providers:
        if provider == "openalex":
            provider_tasks.append((provider, asyncio.create_task(_search_openalex(body.query, body.limit, body.year_from, body.year_to))))
        elif provider == "semantic_scholar":
            provider_tasks.append((provider, asyncio.create_task(_search_semantic_scholar(body.query, body.limit, body.year_from, body.year_to))))
        elif provider == "crossref":
            provider_tasks.append((provider, asyncio.create_task(_search_crossref(body.query, body.limit, body.year_from, body.year_to))))
        elif provider == "arxiv":
            provider_tasks.append((provider, asyncio.create_task(_search_arxiv(body.query, body.limit, body.year_from, body.year_to))))

    merged: list[PaperSearchResult] = []
    used: list[str] = []

    for provider, task in provider_tasks:
        try:
            records = await task
            if records:
                merged.extend(records)
                used.append(provider)
        except Exception:
            continue

    deduped = _dedupe(merged)

    if body.sort_by == "citations":
        deduped.sort(key=lambda r: r.citations_count, reverse=True)
    elif body.sort_by == "year":
        deduped.sort(key=lambda r: r.year or 0, reverse=True)
    else:
        max_cites = max((r.citations_count for r in deduped), default=1) or 1
        for r in deduped:
            cite_score = r.citations_count / max_cites
            recency = ((r.year or 2018) - 2015) / 12
            r.relevance_score = round(min(cite_score * 0.7 + recency * 0.3, 1.0) * 100, 1)
        deduped.sort(key=lambda r: r.relevance_score, reverse=True)

    limited = deduped[: body.limit]
    return SearchResponse(results=limited, total=len(limited), query=body.query, providers_used=used)
