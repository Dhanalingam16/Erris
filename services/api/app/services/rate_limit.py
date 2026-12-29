import time
from dataclasses import dataclass

from redis.asyncio import Redis


@dataclass(frozen=True, slots=True)
class RateLimitResult:
    allowed: bool
    remaining: int
    retry_after_seconds: int


class RedisRateLimiter:
    """Fixed-window per-project rate limiter backed by Redis."""

    def __init__(self, redis: Redis, limit_per_minute: int) -> None:
        self._redis = redis
        self._limit = max(1, limit_per_minute)

    async def check(self, project_id: str, cost: int = 1) -> RateLimitResult:
        now = int(time.time())
        window = now // 60
        retry_after = max(1, 60 - (now % 60))
        key = f"erris:ratelimit:{project_id}:{window}"

        current = await self._redis.incrby(key, cost)
        if current == cost:
            await self._redis.expire(key, 65)

        if current > self._limit:
            return RateLimitResult(
                allowed=False,
                remaining=0,
                retry_after_seconds=retry_after,
            )

        return RateLimitResult(
            allowed=True,
            remaining=max(0, self._limit - current),
            retry_after_seconds=0,
        )
