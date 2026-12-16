from fastapi import APIRouter

from app.api.endpoints import (
    basins,
    benchmarks_models,
    coastal,
    copilot,
    dashboard,
    detections,
    drift,
    environment,
    health,
    hotspots,
    scenes,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(dashboard.router)
api_router.include_router(basins.router)
api_router.include_router(benchmarks_models.router)
api_router.include_router(coastal.router)
api_router.include_router(detections.router)
api_router.include_router(hotspots.router)
api_router.include_router(environment.router)
api_router.include_router(drift.router)
api_router.include_router(copilot.router)
api_router.include_router(scenes.router)
