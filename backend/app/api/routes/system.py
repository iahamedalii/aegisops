"""System overview endpoint powering the AegisOps frontend status bar."""

import asyncio
from typing import Any

from fastapi import APIRouter, Request

router = APIRouter(prefix="/api/v1/system", tags=["system"])


@router.get("/overview")
async def get_system_overview(request: Request) -> dict[str, Any]:
    """Return live dependency readiness, model config, and discovered MCP tools."""
    cfg = request.app.state.settings
    postgres = getattr(request.app.state, "postgres", None)
    redis = getattr(request.app.state, "redis", None)
    ollama = getattr(request.app.state, "ollama", None)
    orch = getattr(request.app.state, "orchestrator", None)

    checks: dict[str, dict[str, Any]] = {}
    if postgres and redis and ollama:
        pg_chk, rd_chk, ol_chk = await asyncio.gather(
            postgres.check_health(),
            redis.check_health(),
            ollama.check_health(),
        )
        checks = {
            "postgres": pg_chk.model_dump(mode="json"),
            "redis": rd_chk.model_dump(mode="json"),
            "ollama": ol_chk.model_dump(mode="json"),
        }

    mcp_tools: list[dict[str, Any]] = []
    if orch is not None:
        for desc in orch.list_mcp_tools():
            mcp_tools.append(
                {
                    "name": desc.name,
                    "server": desc.server,
                    "description": desc.description,
                    "destructive": desc.destructive,
                }
            )

    return {
        "service": cfg.app_name,
        "version": cfg.app_version,
        "environment": cfg.app_env,
        "models": {
            "provider": cfg.llm_provider,
            "chat_model": cfg.ollama_chat_model,
            "coding_model": cfg.ollama_coding_model,
            "embed_model": cfg.ollama_embed_model,
        },
        "checks": checks,
        "mcp_tools": mcp_tools,
    }
