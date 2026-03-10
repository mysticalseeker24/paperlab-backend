from typing import Any, Literal

from pydantic import BaseModel, Field


JobStatus = Literal["pending", "processing", "completed", "failed"]
ImageTier = Literal["auto", "tier_a", "tier_b"]


class ImageGenerateRequest(BaseModel):
    prompt: str = Field(..., min_length=1)
    tier: ImageTier = "auto"
    context: str | None = None
    reference_image: str | None = None
    paper_pdf: str | None = None


class DiagramPatchRequest(BaseModel):
    nodes: list[dict[str, Any]] = Field(default_factory=list)
    edges: list[dict[str, Any]] = Field(default_factory=list)


class JobCreateResponse(BaseModel):
    job_id: str


class JobResponse(BaseModel):
    job_id: str
    status: JobStatus
    progress: int
    result: dict[str, Any] | None = None
    error: str | None = None
