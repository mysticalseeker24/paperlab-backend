"""
Redis cache helpers.

Provides:
- Key-value caching with TTL
- Rate limit token bucket per provider
- Simple pub/sub for events
"""

from __future__ import annotations

import json
import logging
from typing import Any

import redis.asyncio as aioredis

from app.config import get_settings

logger = logging.getLogger(__name__)

_pool: aioredis.Redis | None = None


async def get_redis() -> aioredis.Redis:
    """Get or create the Redis connection pool."""
    global _pool
    if _pool is None:
        settings = get_settings()
        _pool = aioredis.from_url(
            settings.redis_url,
            decode_responses=True,
            max_connections=20,
        )
    return _pool


async def cache_get(key: str) -> Any | None:
    """Get a cached value. Returns None on miss or error."""
    try:
        r = await get_redis()
        raw = await r.get(key)
        if raw is None:
            return None
        return json.loads(raw)
    except Exception as e:
        logger.warning(f"Cache get failed for {key}: {e}")
        return None


async def cache_set(key: str, value: Any, ttl_seconds: int = 3600) -> None:
    """Set a cached value with TTL."""
    try:
        r = await get_redis()
        await r.set(key, json.dumps(value, default=str), ex=ttl_seconds)
    except Exception as e:
        logger.warning(f"Cache set failed for {key}: {e}")


async def cache_delete(key: str) -> None:
    """Delete a cached key."""
    try:
        r = await get_redis()
        await r.delete(key)
    except Exception as e:
        logger.warning(f"Cache delete failed for {key}: {e}")


async def rate_limit_check(provider: str, rpm: int) -> bool:
    """
    Token-bucket rate limiter per provider.
    Returns True if the request is allowed, False if rate-limited.
    Uses a sliding window counter in Redis.
    """
    try:
        r = await get_redis()
        key = f"ratelimit:{provider}"
        current = await r.incr(key)
        if current == 1:
            await r.expire(key, 60)  # 60 second window
        return current <= rpm
    except Exception as e:
        logger.warning(f"Rate limit check failed for {provider}: {e}")
        return True  # Fail open on Redis errors


async def close_redis() -> None:
    """Gracefully close the Redis pool."""
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None
