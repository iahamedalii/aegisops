"""Redis-backed fixed-window rate limiter dependency for orchestrator endpoints."""

import time

from fastapi import HTTPException, Request, status

from app.core.logging import get_logger

logger = get_logger(__name__)


async def enforce_rate_limit(request: Request) -> None:
    """Enforce per-IP requests/minute cap using Redis (fails open if Redis is unavailable)."""
    settings = getattr(request.app.state, "settings", None)
    redis_client = getattr(request.app.state, "redis", None)
    if settings is None or redis_client is None:
        return

    raw_client = getattr(redis_client, "_client", None)
    if raw_client is None:
        return

    limit = int(getattr(settings, "rate_limit_requests_per_minute", 60))
    client_ip = request.client.host if request.client else "unknown"
    bucket = int(time.time() // 60)
    key = f"aegisops:rl:{client_ip}:{bucket}"

    try:
        current = await raw_client.incr(key)
        if current == 1:
            await raw_client.expire(key, 65)
    except Exception as exc:
        logger.warning("rate_limiter_bypassed", error=str(exc))
        return

    if current > limit:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Rate limit exceeded ({limit} requests/minute). Please retry shortly.",
        )
