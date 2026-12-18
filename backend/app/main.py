"""FastAPI application factory and lifespan resource management."""

import asyncio
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.clients.ollama_client import OllamaClient
from app.clients.postgres import PostgresClient
from app.clients.redis_client import RedisClient
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging, get_logger
from app.orchestrator.graph import AegisOrchestrator

# Psycopg async requires SelectorEventLoop on Windows hosts.
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the AegisOps FastAPI application."""
    cfg = settings or get_settings()
    configure_logging(cfg.log_level)
    logger = get_logger(__name__)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        postgres = PostgresClient(
            dsn=cfg.database_url,
            min_size=cfg.postgres_pool_min_size,
            max_size=cfg.postgres_pool_max_size,
        )
        redis = RedisClient(redis_url=cfg.redis_url)
        ollama = OllamaClient(
            base_url=cfg.ollama_base_url,
            required_models=[
                cfg.ollama_chat_model,
                cfg.ollama_coding_model,
                cfg.ollama_embed_model,
            ],
            timeout_seconds=cfg.ollama_timeout_seconds,
        )
        orchestrator = AegisOrchestrator(
            settings=cfg,
            use_postgres_checkpointer=(cfg.app_env != "test"),
        )

        await postgres.start()
        try:
            await orchestrator.start()
        except Exception as exc:
            logger.warning("orchestrator_startup_deferred", error=str(exc))

        app.state.settings = cfg
        app.state.postgres = postgres
        app.state.redis = redis
        app.state.ollama = ollama
        app.state.orchestrator = orchestrator

        logger.info(
            "aegisops_backend_started",
            service=cfg.app_name,
            version=cfg.app_version,
            env=cfg.app_env,
            llm_provider=cfg.llm_provider,
            chat_model=cfg.ollama_chat_model,
            embed_model=cfg.ollama_embed_model,
            rag_mcp_url=cfg.rag_mcp_url,
            ops_mcp_url=cfg.ops_mcp_url,
        )
        try:
            yield
        finally:
            await orchestrator.close()
            await ollama.close()
            await redis.close()
            await postgres.close()
            logger.info("aegisops_backend_stopped")

    app = FastAPI(
        title="AegisOps API",
        version=cfg.app_version,
        description="Multi-Agent Engineering & Incident Copilot API",
        lifespan=lifespan,
    )
    app.state.settings = cfg

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(api_router)
    return app


app = create_app()
