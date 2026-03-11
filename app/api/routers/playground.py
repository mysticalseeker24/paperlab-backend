"""Non-breaking playground preview endpoints for staged integration."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db_session
from app.schemas.session import SessionCreate, SessionResponse, SessionUpdate, StageUpdate
from app.schemas.source import SearchResponse, SourceAddRequest, SourceResponse, SourceSearchRequest
from app.schemas.chat import ChatMessageResponse, ChatSendRequest
from app.schemas.readiness import ReadinessOverview
from app.schemas.tool_run import ToolRunRequest, ToolRunResponse
from app.services.playground_chat import chat_with_sources, get_chat_history, rebuild_source_chunks
from app.services.playground_discovery import search_sources
from app.services.playground_pdf_access import fetch_pdf_bytes, resolve_pdf_url
from app.services.playground_pdf_parser import parse_pdf
from app.services.playground_readiness import evaluate_readiness, get_readiness
from app.services.playground_tools import (
    execute_tool_run,
    get_tool_run,
    list_available_tools,
    list_tool_runs,
)
from app.services.playground_store import (
    add_source,
    create_session,
    get_session,
    get_session_response,
    list_sessions,
    list_sources,
    update_session,
    update_stage,
)
from app.services.playground_chunking import chunk_text, count_tokens

router = APIRouter(prefix="/api/playground", tags=["playground"])


class ChunkPreviewRequest(BaseModel):
    text: str = Field(..., min_length=1)
    max_tokens: int = Field(default=512, ge=64, le=2048)
    overlap_tokens: int = Field(default=64, ge=0, le=512)
    respect_sections: bool = True


DBSession = Annotated[AsyncSession, Depends(get_db_session)]


def _safe_filename(name: str) -> str:
    cleaned = "".join(c for c in name if c.isalnum() or c in "._- ").strip()
    return cleaned or "paper.pdf"


@router.get("/health")
async def playground_health():
    return {
        "status": "ok",
        "phase": "slice2",
        "message": "Playground staged integration endpoints active.",
    }


@router.post("/chunk-preview")
async def playground_chunk_preview(request: ChunkPreviewRequest):
    chunks = chunk_text(
        request.text,
        max_tokens=request.max_tokens,
        overlap_tokens=request.overlap_tokens,
        respect_sections=request.respect_sections,
    )
    return {
        "chunk_count": len(chunks),
        "input_tokens": count_tokens(request.text),
        "chunks": chunks,
    }


@router.post("/sessions", response_model=SessionResponse)
async def playground_create_session(request: SessionCreate, session: DBSession):
    return await create_session(session, request)


@router.get("/sessions", response_model=list[SessionResponse])
async def playground_list_sessions(
    session: DBSession,
    user_id: str = Query(default="default-user"),
    limit: int = Query(default=50, ge=1, le=200),
):
    return await list_sessions(session, user_id=user_id, limit=limit)


@router.get("/sessions/{session_id}", response_model=SessionResponse)
async def playground_get_session(session_id: str, session: DBSession):
    response = await get_session_response(session, session_id)
    if response is None:
        raise HTTPException(status_code=404, detail=f"Playground session not found: {session_id}")
    return response


@router.patch("/sessions/{session_id}", response_model=SessionResponse)
async def playground_update_session(session_id: str, request: SessionUpdate, session: DBSession):
    row = await get_session(session, session_id)
    if not row:
        raise HTTPException(status_code=404, detail=f"Playground session not found: {session_id}")
    return await update_session(session, row, request)


@router.patch("/sessions/{session_id}/stage", response_model=SessionResponse)
async def playground_update_stage(session_id: str, request: StageUpdate, session: DBSession):
    row = await get_session(session, session_id)
    if not row:
        raise HTTPException(status_code=404, detail=f"Playground session not found: {session_id}")
    return await update_stage(session, row, request)


@router.post("/sessions/{session_id}/sources", response_model=SourceResponse)
async def playground_add_source(session_id: str, request: SourceAddRequest, session: DBSession):
    row = await get_session(session, session_id)
    if not row:
        raise HTTPException(status_code=404, detail=f"Playground session not found: {session_id}")
    return await add_source(session, session_id, request)


@router.get("/sessions/{session_id}/sources", response_model=list[SourceResponse])
async def playground_list_sources(session_id: str, session: DBSession):
    row = await get_session(session, session_id)
    if not row:
        raise HTTPException(status_code=404, detail=f"Playground session not found: {session_id}")
    return await list_sources(session, session_id)


@router.post("/sessions/{session_id}/sources/search", response_model=SearchResponse)
async def playground_search_sources(session_id: str, request: SourceSearchRequest, session: DBSession):
    row = await get_session(session, session_id)
    if not row:
        raise HTTPException(status_code=404, detail=f"Playground session not found: {session_id}")
    return await search_sources(request)


@router.post("/sources/search", response_model=SearchResponse)
async def playground_search_sources_global(request: SourceSearchRequest):
    """Reference-compatible source search route without session binding."""
    return await search_sources(request)


@router.get("/sources/pdf-resolve")
async def playground_resolve_pdf(url: str | None = Query(default=None), doi: str | None = Query(default=None)):
    resolved = await resolve_pdf_url(url, doi)
    return {"resolved_url": resolved, "found": bool(resolved)}


@router.get("/sources/pdf-proxy")
async def playground_pdf_proxy(url: str | None = Query(default=None), doi: str | None = Query(default=None)):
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


@router.post("/sessions/{session_id}/sources/{source_id}/index")
async def playground_index_source_chunks(session_id: str, source_id: str, session: DBSession):
    row = await get_session(session, session_id)
    if not row:
        raise HTTPException(status_code=404, detail=f"Playground session not found: {session_id}")

    source_rows = await list_sources(session, session_id)
    source = next((src for src in source_rows if str(src.id) == source_id), None)
    if source is None:
        raise HTTPException(status_code=404, detail=f"Playground source not found: {source_id}")

    # Reload ORM row for mutating operations.
    from app.db.models import PlaygroundSource
    source_orm = await session.get(PlaygroundSource, source_id)
    if source_orm is None:
        raise HTTPException(status_code=404, detail=f"Playground source not found: {source_id}")

    chunk_count = await rebuild_source_chunks(session, source_orm)
    return {"source_id": source_id, "chunk_count": chunk_count}


@router.post("/sessions/{session_id}/sources/upload", response_model=SourceResponse)
async def playground_upload_source_pdf(session_id: str, session: DBSession, file: UploadFile = File(...)):
    row = await get_session(session, session_id)
    if not row:
        raise HTTPException(status_code=404, detail=f"Playground session not found: {session_id}")

    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are accepted")

    from app.config import OUTPUT_DIR
    from app.db.models import PlaygroundSource

    upload_dir = OUTPUT_DIR / "playground_uploads" / session_id
    upload_dir.mkdir(parents=True, exist_ok=True)
    safe_name = _safe_filename(file.filename)
    file_path = upload_dir / safe_name

    content = await file.read()
    file_path.write_bytes(content)

    try:
        parsed = parse_pdf(str(file_path))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to parse PDF: {exc}")

    source = PlaygroundSource(
        session_id=session_id,
        external_id=f"upload:{safe_name}",
        provider="upload",
        title=parsed.title or file.filename,
        authors=parsed.authors,
        abstract=parsed.abstract,
        is_uploaded=True,
        file_path=str(file_path),
        open_access_url=None,
    )
    session.add(source)
    await session.commit()
    await session.refresh(source)

    try:
        await rebuild_source_chunks(session, source)
    except Exception:
        # Upload should still succeed even if indexing fails.
        pass

    return SourceResponse.model_validate(source)


@router.post("/sessions/{session_id}/chat", response_model=ChatMessageResponse)
async def playground_chat(session_id: str, request: ChatSendRequest, session: DBSession):
    row = await get_session(session, session_id)
    if not row:
        raise HTTPException(status_code=404, detail=f"Playground session not found: {session_id}")
    return await chat_with_sources(session, session_id, request.message)


@router.get("/sessions/{session_id}/chat", response_model=list[ChatMessageResponse])
async def playground_chat_history(session_id: str, session: DBSession, limit: int = Query(default=100, ge=1, le=300)):
    row = await get_session(session, session_id)
    if not row:
        raise HTTPException(status_code=404, detail=f"Playground session not found: {session_id}")
    return await get_chat_history(session, session_id, limit=limit)


@router.post("/sessions/{session_id}/readiness/evaluate", response_model=ReadinessOverview)
async def playground_readiness_evaluate(session_id: str, session: DBSession):
    row = await get_session(session, session_id)
    if not row:
        raise HTTPException(status_code=404, detail=f"Playground session not found: {session_id}")
    return await evaluate_readiness(session, session_id)


@router.get("/sessions/{session_id}/readiness", response_model=ReadinessOverview)
async def playground_readiness_get(session_id: str, session: DBSession):
    row = await get_session(session, session_id)
    if not row:
        raise HTTPException(status_code=404, detail=f"Playground session not found: {session_id}")
    return await get_readiness(session, session_id)


@router.get("/tools")
async def playground_list_tools():
    return {"tools": list_available_tools()}


@router.post("/tools/{tool_id}", response_model=ToolRunResponse)
async def playground_run_tool(tool_id: str, request: ToolRunRequest, session: DBSession):
    try:
        return await execute_tool_run(session, tool_id, request)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/tools/runs/{session_id}", response_model=list[ToolRunResponse])
async def playground_get_tool_runs(session_id: str, session: DBSession, tool_id: str | None = None):
    row = await get_session(session, session_id)
    if not row:
        raise HTTPException(status_code=404, detail=f"Playground session not found: {session_id}")
    return await list_tool_runs(session, session_id, tool_id=tool_id)


@router.get("/tools/runs/{session_id}/{run_id}", response_model=ToolRunResponse)
async def playground_get_tool_run(session_id: str, run_id: str, session: DBSession):
    row = await get_session(session, session_id)
    if not row:
        raise HTTPException(status_code=404, detail=f"Playground session not found: {session_id}")

    run = await get_tool_run(session, session_id, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Tool run not found")
    return run
