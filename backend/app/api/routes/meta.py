"""Runtime metadata endpoint for frontend and diagnostics."""

from fastapi import APIRouter, Request

from app.core.config import Settings, get_settings
from app.schemas.health import RuntimeMetaResponse

router = APIRouter(prefix="/api/v1", tags=["meta"])


@router.get("/meta", response_model=RuntimeMetaResponse)
async def runtime_meta(request: Request) -> RuntimeMetaResponse:
    """Expose non-sensitive runtime configuration."""
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    return RuntimeMetaResponse(
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        llm_provider=settings.llm_provider,
        chat_model=settings.ollama_chat_model,
        coding_model=settings.ollama_coding_model,
        embed_model=settings.ollama_embed_model,
    )
