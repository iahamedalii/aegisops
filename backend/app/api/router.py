"""Root API router aggregator."""

from fastapi import APIRouter

from app.api.routes.health import router as health_router
from app.api.routes.meta import router as meta_router
from app.api.routes.orchestrator import router as orchestrator_router
from app.api.routes.system import router as system_router

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(meta_router)
api_router.include_router(orchestrator_router)
api_router.include_router(system_router)
