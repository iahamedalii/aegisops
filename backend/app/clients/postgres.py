"""Async PostgreSQL client with connection pooling and pgvector verification."""

import time

from psycopg_pool import AsyncConnectionPool

from app.core.logging import get_logger
from app.schemas.health import DependencyCheck

logger = get_logger(__name__)


class PostgresClient:
    """Manages an async psycopg connection pool for AegisOps."""

    def __init__(
        self,
        dsn: str,
        min_size: int = 1,
        max_size: int = 10,
    ) -> None:
        self._dsn = dsn
        self._pool = AsyncConnectionPool(
            conninfo=dsn,
            min_size=min_size,
            max_size=max_size,
            open=False,
            kwargs={"connect_timeout": 3},
        )
        self._opened = False

    async def start(self) -> None:
        """Open the connection pool without crashing liveness if DB is starting up."""
        if self._opened:
            return
        try:
            await self._pool.open(wait=False)
            self._opened = True
            logger.info("postgres_pool_initialized")
        except Exception as exc:
            logger.warning("postgres_pool_init_deferred", error=str(exc))

    async def close(self) -> None:
        """Close all pooled connections gracefully."""
        if self._opened:
            await self._pool.close()
            self._opened = False
            logger.info("postgres_pool_closed")

    async def check_health(self) -> DependencyCheck:
        """Verify PostgreSQL connectivity and that the pgvector extension is enabled."""
        start = time.perf_counter()
        try:
            if not self._opened:
                await self._pool.open(wait=False)
                self._opened = True

            async with self._pool.connection(timeout=3.0) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        "SELECT extname FROM pg_extension WHERE extname = 'vector';"
                    )
                    row = await cur.fetchone()

            elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
            if row and row[0] == "vector":
                return DependencyCheck(
                    status="ok",
                    latency_ms=elapsed_ms,
                    detail="pgvector enabled",
                )
            return DependencyCheck(
                status="degraded",
                latency_ms=elapsed_ms,
                detail="connected, but pgvector extension is missing",
            )
        except Exception as exc:
            elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
            logger.error("postgres_health_check_failed", error=str(exc))
            return DependencyCheck(
                status="error",
                latency_ms=elapsed_ms,
                detail=f"connection failed: {exc}",
            )
