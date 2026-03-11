"""Non-breaking playground preview endpoints for staged integration."""

from __future__ import annotations

from pydantic import BaseModel, Field
from fastapi import APIRouter

from app.services.playground_chunking import chunk_text, count_tokens

router = APIRouter(prefix="/api/playground", tags=["playground"])


class ChunkPreviewRequest(BaseModel):
    text: str = Field(..., min_length=1)
    max_tokens: int = Field(default=512, ge=64, le=2048)
    overlap_tokens: int = Field(default=64, ge=0, le=512)
    respect_sections: bool = True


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
