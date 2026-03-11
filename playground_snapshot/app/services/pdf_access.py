"""Utilities for resolving and proxying paper PDF URLs."""

from __future__ import annotations

import re
from urllib.parse import urljoin, urlparse

import httpx

USER_AGENT = "PaperLabs/1.0 (+https://localhost)"
_MAX_HTML_BYTES = 400_000


def _is_safe_http_url(url: str) -> bool:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        return False
    host = (parsed.hostname or "").lower()
    if host in {"", "localhost", "127.0.0.1", "::1"}:
        return False
    return True


def _normalize_doi(doi: str | None) -> str | None:
    if not doi:
        return None
    value = doi.strip()
    value = re.sub(r"^https?://(dx\.)?doi\.org/", "", value, flags=re.IGNORECASE)
    return value or None


def _doi_url(doi: str | None) -> str | None:
    normalized = _normalize_doi(doi)
    if not normalized:
        return None
    return f"https://doi.org/{normalized}"


def _extract_pdf_candidates(html: str, base_url: str) -> list[str]:
    candidates: list[str] = []

    # Common metadata tags used by publisher pages.
    meta_patterns = [
        r'<meta[^>]+name=["\']citation_pdf_url["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+property=["\']og:url["\'][^>]+content=["\']([^"\']+\.pdf(?:\?[^"\']*)?)["\']',
        r'<meta[^>]+name=["\']dc\.identifier["\'][^>]+content=["\']([^"\']+\.pdf(?:\?[^"\']*)?)["\']',
    ]
    for pattern in meta_patterns:
        for match in re.findall(pattern, html, flags=re.IGNORECASE):
            candidates.append(urljoin(base_url, match))

    # Fallback: grab any PDF-looking href.
    href_matches = re.findall(
        r'href=["\']([^"\']+\.pdf(?:\?[^"\']*)?)["\']',
        html,
        flags=re.IGNORECASE,
    )
    for href in href_matches:
        candidates.append(urljoin(base_url, href))

    # arXiv abstract pages -> direct PDF URL.
    parsed = urlparse(base_url)
    if parsed.hostname and "arxiv.org" in parsed.hostname and "/abs/" in parsed.path:
        candidates.append(base_url.replace("/abs/", "/pdf/") + ".pdf")

    deduped: list[str] = []
    seen: set[str] = set()
    for c in candidates:
        if c not in seen and _is_safe_http_url(c):
            deduped.append(c)
            seen.add(c)
    return deduped


async def _looks_like_pdf(url: str, client: httpx.AsyncClient) -> tuple[bool, str | None]:
    if not _is_safe_http_url(url):
        return False, None

    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/pdf,text/html;q=0.9,*/*;q=0.8",
    }

    resp = await client.get(url, headers=headers, follow_redirects=True)
    final_url = str(resp.url)
    content_type = (resp.headers.get("content-type") or "").lower()

    if "application/pdf" in content_type or final_url.lower().endswith(".pdf"):
        return True, final_url

    # Some servers return octet-stream for PDFs.
    prefix = resp.content[:5]
    if prefix == b"%PDF-":
        return True, final_url

    return False, final_url


async def resolve_pdf_url(open_access_url: str | None, doi: str | None = None) -> str | None:
    """Resolve a likely direct PDF URL from OA/DOI links and landing pages."""
    seeds = [open_access_url, _doi_url(doi)]
    candidates = [u for u in seeds if u and _is_safe_http_url(u)]
    if not candidates:
        return None

    async with httpx.AsyncClient(timeout=20.0) as client:
        visited: set[str] = set()

        while candidates:
            candidate = candidates.pop(0)
            if candidate in visited:
                continue
            visited.add(candidate)

            try:
                is_pdf, final_url = await _looks_like_pdf(candidate, client)
                if is_pdf and final_url:
                    return final_url

                if not final_url:
                    continue

                # Parse HTML and discover PDF links.
                resp = await client.get(
                    final_url,
                    headers={"User-Agent": USER_AGENT, "Accept": "text/html,*/*"},
                    follow_redirects=True,
                )
                ctype = (resp.headers.get("content-type") or "").lower()
                if "html" not in ctype and "%PDF-" not in resp.text[:10]:
                    continue

                html = resp.text[:_MAX_HTML_BYTES]
                discovered = _extract_pdf_candidates(html, str(resp.url))
                for url in discovered:
                    if url not in visited:
                        candidates.append(url)
            except Exception:
                continue

    return None


async def fetch_pdf_bytes(url: str, max_bytes: int = 30_000_000) -> tuple[bytes, str]:
    """Download PDF bytes with size guard; returns bytes and final URL."""
    if not _is_safe_http_url(url):
        raise ValueError("Unsafe or unsupported URL")

    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/pdf,*/*;q=0.8",
    }

    async with httpx.AsyncClient(timeout=30.0) as client:
        async with client.stream("GET", url, headers=headers, follow_redirects=True) as resp:
            resp.raise_for_status()
            final_url = str(resp.url)

            chunks: list[bytes] = []
            total = 0
            async for chunk in resp.aiter_bytes(chunk_size=64 * 1024):
                if not chunk:
                    continue
                total += len(chunk)
                if total > max_bytes:
                    raise ValueError("PDF exceeds maximum allowed size")
                chunks.append(chunk)

            payload = b"".join(chunks)
            if not payload.startswith(b"%PDF-"):
                raise ValueError("URL did not return a valid PDF document")

            return payload, final_url
