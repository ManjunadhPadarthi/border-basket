import redis.asyncio as redis

from shared.config import get_settings

_pool: redis.Redis | None = None


async def get_redis() -> redis.Redis:
    global _pool
    if _pool is None:
        _pool = redis.from_url(
            get_settings().REDIS_URL, decode_responses=True
        )
    return _pool
