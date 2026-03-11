import logging
from typing import Any

from arq import create_pool
from arq.connections import RedisSettings

from app.config import ARQ_REDIS_DATABASE, ARQ_REDIS_HOST, ARQ_REDIS_PASSWORD, ARQ_REDIS_PORT

logger = logging.getLogger(__name__)

_arq_redis_pool: Any | None = None


def get_arq_pool() -> Any | None:
    return _arq_redis_pool


async def init_arq_pool() -> bool:
    """Initialize a shared ARQ Redis pool for enqueue operations."""
    global _arq_redis_pool

    if _arq_redis_pool is not None:
        return True

    try:
        _arq_redis_pool = await create_pool(
            RedisSettings(
                host=ARQ_REDIS_HOST,
                port=ARQ_REDIS_PORT,
                password=ARQ_REDIS_PASSWORD,
                database=ARQ_REDIS_DATABASE,
                conn_retries=1,
                conn_timeout=1,
            )
        )
        logger.info("ARQ Redis pool initialized (%s:%s/%s)", ARQ_REDIS_HOST, ARQ_REDIS_PORT, ARQ_REDIS_DATABASE)
        return True
    except Exception as exc:
        _arq_redis_pool = None
        logger.warning("ARQ Redis initialization failed; inline fallback remains active: %s", exc)
        return False


async def close_arq_pool() -> None:
    """Close the shared ARQ Redis pool during application shutdown."""
    global _arq_redis_pool

    pool = _arq_redis_pool
    _arq_redis_pool = None
    if pool is None:
        return

    try:
        await pool.close()
        logger.info("ARQ Redis pool closed")
    except Exception as exc:
        logger.warning("ARQ Redis pool close failed: %s", exc)
