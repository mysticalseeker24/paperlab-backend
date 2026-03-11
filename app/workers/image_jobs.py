import logging

from app.db.session import SessionLocal
from app.services.image_service import (
    build_generation_prompt,
    complete_job,
    fail_job,
    generate_tier_a_result,
    generate_tier_b_result,
    get_job,
    set_job_processing,
    update_job_progress,
)

logger = logging.getLogger(__name__)


async def run_image_job(ctx: dict, job_id: str) -> None:
    """ARQ task entrypoint for durable image generation jobs."""
    _ = ctx
    async with SessionLocal() as session:
        job = await get_job(session, job_id)
        if not job:
            logger.error("Image job not found: %s", job_id)
            return

        try:
            await set_job_processing(session, job_id, progress=15)
            await update_job_progress(session, job_id, 45)

            reference_image = None
            paper_pdf = None
            num_images = 1
            if job.context:
                try:
                    import json
                    ctx_dict = json.loads(job.context)
                    if isinstance(ctx_dict, dict) and "reference_image" in ctx_dict:
                        reference_image = ctx_dict["reference_image"]
                    if isinstance(ctx_dict, dict) and "paper_pdf" in ctx_dict:
                        paper_pdf = ctx_dict["paper_pdf"]
                    if isinstance(ctx_dict, dict) and "num_images" in ctx_dict:
                        num_images = int(ctx_dict["num_images"])
                except Exception:
                    pass

            num_images = max(1, min(6, num_images))

            enriched_prompt = await build_generation_prompt(job.prompt, paper_pdf=paper_pdf)

            if job.tier == "tier_b":
                result_payload = await generate_tier_b_result(enriched_prompt, job_id)
            else:
                result_payload = await generate_tier_a_result(
                    enriched_prompt,
                    reference_image=reference_image,
                    num_images=num_images,
                )

            await update_job_progress(session, job_id, 90)
            await complete_job(session, job_id, result_payload)
        except Exception as exc:
            logger.exception("Image job failed: %s", job_id)
            await fail_job(session, job_id, str(exc))
