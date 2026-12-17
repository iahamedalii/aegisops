"""Async Redis client for caching, rate limiting, and readiness probes."""

import time

from redis.asyncio import Redis

from app.core.logging import get_logger
from app.schemas.health import DependencyCheck

logger = get_logger(__name__)


class RedisClient:
    """Thin async wrapper around redis.asyncio.Redis."""

    def __init__(self, redis_url: str) -> None:
        self._client = Redis.from_url(
            redis_url,
            decode_responses=True,
            socket_connect_timeout=3.0,
            socket_timeout=3.0,
        )

    @property
    def client(self) -> Redis:
        """Expose underlying async Redis client for Phase 5 caching/throttling."""
        return self._client

    async def close(self) -> None:
        """Close the Redis connection pool."""
        await self._client.aclose()
        logger.info("redis_client_closed")

    async def check_health(self) -> DependencyCheck:
        """Ping Redis and measure round-trip latency."""
        start = time.perf_counter()
        try:
            pong = await self._client.ping()
            elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
            if pong:
                return DependencyCheck(
                    status="ok",
                    latency_ms=elapsed_ms,
                    detail="PONG",
                )
            return DependencyCheck(
                status="error",
                latency_ms=elapsed_ms,
                detail="unexpected ping response",
            )
        except Exception as exc:
            elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
            logger.error("redis_health_check_failed", error=str(exc))
            return DependencyCheck(
                status="error",
                latency_ms=elapsed_ms,
                detail=f"ping failed: {exc}",
            )
