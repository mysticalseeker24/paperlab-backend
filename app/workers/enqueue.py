import asyncio
import logging

from arq import create_pool
from arq.connections import RedisSettings

from app.config import ARQ_REDIS_DATABASE, ARQ_REDIS_HOST, ARQ_REDIS_PASSWORD, ARQ_REDIS_PORT
from app.workers.image_jobs import run_image_job

logger = logging.getLogger(__name__)


async def enqueue_image_job(job_id: str) -> None:
    """
    Enqueue ARQ job; fallback to local async execution if Redis is unavailable.
    This keeps local dev/testing usable while preserving ARQ-first architecture.
    """
    try:
        redis = await create_pool(
            RedisSettings(
                host=ARQ_REDIS_HOST,
                port=ARQ_REDIS_PORT,
                password=ARQ_REDIS_PASSWORD,
                database=ARQ_REDIS_DATABASE,
                conn_retries=1,
                conn_timeout=1,
            )
        )
        await redis.enqueue_job("run_image_job", job_id)
    except Exception as exc:
        logger.warning("ARQ enqueue failed; running job inline fallback: %s", exc)
        asyncio.create_task(run_image_job({}, job_id))
