import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db_session
from app.models.image_jobs import DiagramPatchRequest, ImageGenerateRequest, JobCreateResponse, JobResponse
from app.services.image_service import create_job, get_job, job_to_response, patch_tier_b_graph
from app.workers.enqueue import enqueue_image_job

router = APIRouter(prefix="/api/images", tags=["images"])


@router.post("/generate", response_model=JobCreateResponse)
async def generate_image(
    request: ImageGenerateRequest,
    session: AsyncSession = Depends(get_db_session),
):
    prompt = request.prompt.strip()
    if not prompt:
        raise HTTPException(status_code=400, detail="Prompt is required.")

    job_id = str(uuid.uuid4())
    import json
    # Merge media/context payload into durable job context JSON
    job_context = request.context
    if request.reference_image or request.paper_pdf or request.num_images:
        ctx_dict = {
            "original_context": request.context,
            "reference_image": request.reference_image,
            "paper_pdf": request.paper_pdf,
            "num_images": request.num_images,
        }
        job_context = json.dumps(ctx_dict)

    await create_job(
        session,
        job_id=job_id,
        prompt=prompt,
        tier=request.tier,
        context=job_context,
    )

    await enqueue_image_job(job_id)
    return JobCreateResponse(job_id=job_id)


@router.patch("/diagrams/{job_id}", response_model=JobResponse)
async def patch_diagram(
    job_id: str,
    patch: DiagramPatchRequest,
    session: AsyncSession = Depends(get_db_session),
):
    existing = await get_job(session, job_id)
    if not existing:
        raise HTTPException(status_code=404, detail=f"Job not found: {job_id}")

    if existing.status != "completed":
        raise HTTPException(status_code=409, detail="Diagram can only be patched after job completion.")

    updated = await patch_tier_b_graph(session, job_id, patch.nodes, patch.edges)
    if not updated:
        raise HTTPException(status_code=404, detail=f"Job not found: {job_id}")

    return JobResponse(**job_to_response(updated))
