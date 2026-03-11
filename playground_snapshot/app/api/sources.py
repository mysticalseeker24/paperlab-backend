"""
Source endpoints — paper search, add, remove, upload PDF.
"""

from __future__ import annotations

import uuid
import logging
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Query
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.config import get_settings
from app.models.source import PlaygroundSource
from app.models.session import PlaygroundSession
from app.schemas.source import (
    SourceSearchRequest,
    SourceAddRequest,
    SourceResponse,
    SearchResponse,
    PaperSearchResult,
)
from app.providers.aggregator import search_papers
from app.services.embedding import embed_and_store_chunks, ensure_source_embedded
from app.services.pdf_access import fetch_pdf_bytes, resolve_pdf_url
from app.services.pdf_parser import parse_pdf

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/sources", tags=["sources"])


def _safe_filename(name: str) -> str:
    cleaned = "".join(c for c in name if c.isalnum() or c in "._- ").strip()
    return cleaned or "paper.pdf"


async def _try_ingest_remote_pdf(
    source: PlaygroundSource,
    *,
    session_id: uuid.UUID,
) -> str | None:
    """Try to resolve + ingest a remote PDF for full-text RAG. Returns best embedding text."""
    resolved = await resolve_pdf_url(source.open_access_url, source.doi)
    if not resolved:
        return None

    source.open_access_url = resolved

    try:
        pdf_bytes, final_url = await fetch_pdf_bytes(resolved)
    except Exception as exc:
        logger.info("Could not download PDF for source %s: %s", source.id, exc)
        return None

    settings = get_settings()
    pdf_dir = settings.storage_path / str(session_id) / "remote_pdfs"
    pdf_dir.mkdir(parents=True, exist_ok=True)
    file_path = pdf_dir / f"{source.id}.pdf"
    file_path.write_bytes(pdf_bytes)

    try:
        parsed = parse_pdf(file_path)
    except Exception as exc:
        logger.warning("Failed to parse downloaded PDF for source %s: %s", source.id, exc)
        return None

    source.file_path = str(file_path)
    source.metadata_ = {
        **(source.metadata_ or {}),
        "resolved_pdf_url": final_url,
        "remote_pdf_ingested": True,
        "remote_pdf_page_count": parsed.page_count,
    }

    if not source.abstract and parsed.abstract:
        source.abstract = parsed.abstract[:3000]

    return parsed.full_text or parsed.abstract or None


@router.post("/search", response_model=SearchResponse)
async def search_papers_endpoint(
    body: SourceSearchRequest,
):
    """Search papers across multiple providers."""
    papers, providers_used = await search_papers(
        body.query,
        providers=body.providers,
        limit=body.limit,
        year_from=body.year_from,
        year_to=body.year_to,
        sort_by=body.sort_by,
    )

    results = [
        PaperSearchResult(
            external_id=p.external_id,
            provider=p.provider,
            doi=p.doi,
            title=p.title,
            authors=p.authors_display or (
                p.authors[0] + " et al." if len(p.authors) > 1
                else p.authors[0] if p.authors else "Unknown"
            ),
            venue=p.venue,
            year=p.year,
            abstract=p.abstract,
            citations_count=p.citations_count,
            relevance_score=p.relevance_score,
            tags=p.tags,
            open_access_url=p.open_access_url,
        )
        for p in papers
    ]

    return SearchResponse(
        results=results,
        total=len(results),
        query=body.query,
        providers_used=providers_used,
    )


@router.get("/pdf-resolve")
async def resolve_pdf_endpoint(
    url: str | None = Query(default=None),
    doi: str | None = Query(default=None),
):
    """Resolve a candidate URL/DOI to a direct PDF URL if possible."""
    resolved = await resolve_pdf_url(url, doi)
    return {
        "resolved_url": resolved,
        "found": bool(resolved),
    }


@router.get("/pdf-proxy")
async def pdf_proxy(
    url: str | None = Query(default=None),
    doi: str | None = Query(default=None),
):
    """Proxy PDFs to bypass iframe blocking/X-Frame-Options on publisher pages."""
    resolved = await resolve_pdf_url(url, doi)
    if not resolved:
        raise HTTPException(status_code=404, detail="No embeddable PDF URL found")

    try:
        payload, final_url = await fetch_pdf_bytes(resolved)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Unable to fetch PDF: {exc}")

    headers = {
        "Content-Disposition": f'inline; filename="{_safe_filename(Path(final_url).name or "paper.pdf")}"',
        "Cache-Control": "public, max-age=3600",
        "X-Resolved-Pdf-Url": final_url,
    }
    return Response(content=payload, media_type="application/pdf", headers=headers)


@router.post("/{session_id}", response_model=SourceResponse, status_code=201)
async def add_source(
    session_id: uuid.UUID,
    body: SourceAddRequest,
    db: AsyncSession = Depends(get_db),
):
    """Add a paper to a session's source library."""
    # Verify session exists
    session = await db.execute(
        select(PlaygroundSession).where(PlaygroundSession.id == session_id)
    )
    if session.scalar_one_or_none() is None:
        raise HTTPException(status_code=404, detail="Session not found")

    # Check for duplicates
    existing = await db.execute(
        select(PlaygroundSource).where(
            PlaygroundSource.session_id == session_id,
            PlaygroundSource.external_id == body.external_id,
        )
    )
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(status_code=409, detail="Source already added to this session")

    source = PlaygroundSource(
        session_id=session_id,
        external_id=body.external_id,
        provider=body.provider,
        doi=body.doi,
        title=body.title,
        authors=body.authors,
        venue=body.venue,
        year=body.year,
        abstract=body.abstract,
        citations_count=body.citations_count,
        relevance_score=body.relevance_score,
        tags=body.tags,
        open_access_url=body.open_access_url,
    )
    db.add(source)
    await db.flush()

    # Build the strongest text we can for RAG: full PDF text when available, otherwise metadata/abstract.
    text_for_embedding = source.abstract or source.title
    try:
        remote_text = await _try_ingest_remote_pdf(source, session_id=session_id)
        if remote_text:
            text_for_embedding = remote_text
    except Exception as e:
        logger.info("Remote PDF ingestion skipped for source %s: %s", source.id, e)

    if text_for_embedding:
        try:
            await embed_and_store_chunks(db, source.id, text_for_embedding)
        except Exception as e:
            logger.warning(f"Failed to embed source {source.id}: {e}")

    return source


@router.get("/{session_id}", response_model=list[SourceResponse])
async def list_sources(
    session_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """List all sources in a session."""
    result = await db.execute(
        select(PlaygroundSource)
        .where(PlaygroundSource.session_id == session_id)
        .order_by(PlaygroundSource.created_at.desc())
    )
    return result.scalars().all()


@router.delete("/{session_id}/{source_id}", status_code=204)
async def remove_source(
    session_id: uuid.UUID,
    source_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """Remove a source from a session."""
    result = await db.execute(
        select(PlaygroundSource).where(
            PlaygroundSource.id == source_id,
            PlaygroundSource.session_id == session_id,
        )
    )
    source = result.scalar_one_or_none()
    if source is None:
        raise HTTPException(status_code=404, detail="Source not found")
    await db.delete(source)
    await db.flush()


@router.post("/{session_id}/upload", response_model=SourceResponse, status_code=201)
async def upload_pdf(
    session_id: uuid.UUID,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
):
    """Upload and ingest a PDF file as a source."""
    # Verify session
    session = await db.execute(
        select(PlaygroundSession).where(PlaygroundSession.id == session_id)
    )
    if session.scalar_one_or_none() is None:
        raise HTTPException(status_code=404, detail="Session not found")

    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are accepted")

    # Save file
    settings = get_settings()
    upload_dir = settings.storage_path / str(session_id)
    upload_dir.mkdir(parents=True, exist_ok=True)

    # Sanitize filename
    safe_name = _safe_filename(file.filename)
    file_path = upload_dir / safe_name

    content = await file.read()
    file_path.write_bytes(content)

    # Parse PDF
    parsed = parse_pdf(str(file_path))

    # Create source
    source = PlaygroundSource(
        session_id=session_id,
        external_id=f"upload:{safe_name}",
        provider="upload",
        title=parsed.title or file.filename,
        authors=parsed.authors,
        abstract=parsed.abstract,
        is_uploaded=True,
        file_path=str(file_path),
        metadata_=parsed.metadata,
    )
    db.add(source)
    await db.flush()

    # Chunk and embed
    text = parsed.full_text or parsed.abstract or source.title
    try:
        await embed_and_store_chunks(db, source.id, text)
    except Exception as e:
        logger.warning(f"Failed to embed uploaded PDF {source.id}: {e}")

    return source


@router.post("/{session_id}/re-embed")
async def re_embed_sources(
    session_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """Re-embed all sources in a session with enriched content (title+authors+abstract)."""
    sources_q = await db.execute(
        select(PlaygroundSource).where(PlaygroundSource.session_id == session_id)
    )
    sources = sources_q.scalars().all()
    if not sources:
        raise HTTPException(status_code=404, detail="No sources found")

    results = []
    for source in sources:
        try:
            count = await ensure_source_embedded(db, source, force=True)
            results.append({"source_id": str(source.id), "title": source.title, "chunks": count})
        except Exception as e:
            logger.warning("Re-embed failed for source %s: %s", source.id, e)
            results.append({"source_id": str(source.id), "title": source.title, "error": str(e)})

    await db.commit()
    return {"re_embedded": len(results), "results": results}


