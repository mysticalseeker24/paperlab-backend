import asyncio
import logging

from app.workers.runtime import get_arq_pool, init_arq_pool
from app.workers.image_jobs import run_image_job

logger = logging.getLogger(__name__)


async def enqueue_image_job(job_id: str) -> None:
    """
    Enqueue ARQ job; fallback to local async execution if Redis is unavailable.
    This keeps local dev/testing usable while preserving ARQ-first architecture.
    """
    try:
        redis = get_arq_pool()
        if redis is None:
            await init_arq_pool()
            redis = get_arq_pool()

        if redis is None:
            raise RuntimeError("ARQ Redis pool unavailable")

        await redis.enqueue_job("run_image_job", job_id)
    except Exception as exc:
        logger.warning("ARQ enqueue failed; running job inline fallback: %s", exc)
        asyncio.create_task(run_image_job({}, job_id))
