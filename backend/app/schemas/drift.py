from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.common import GeoJsonGeometry, PaginationMeta


class CreateDriftRunRequest(BaseModel):
    detection_id: str = Field(min_length=1, description='Detection UUID or external_code')
    duration_hours: int = Field(default=120, ge=1, le=240)
    particle_count: int = Field(default=2500, ge=100, le=50000)
    windage_percent: float = Field(default=1.5, ge=0.0, le=20.0)
    stokes_drift_enabled: bool = True


class DriftTrajectoryPointOut(BaseModel):
    particle_id: int
    forecast_hour: int
    timestamp_utc: datetime
    latitude: float
    longitude: float
    position_geojson: GeoJsonGeometry | None
    particle_status: str
    is_simulated: bool


class DriftRunResponse(BaseModel):
    id: UUID
    run_code: str
    detection_id: UUID
    opendrift_model: str
    windage_factor: float
    stokes_drift_enabled: bool
    duration_hours: int
    particle_count: int
    started_at_utc: datetime
    completed_at_utc: datetime | None
    status: str
    config: dict[str, Any]
    results_metadata: dict[str, Any]
    trajectory_geojson: GeoJsonGeometry | None
    is_synthetic: bool


class DriftRunDetailResponse(DriftRunResponse):
    trajectories: list[DriftTrajectoryPointOut]


class DriftRunListResponse(BaseModel):
    items: list[DriftRunResponse]
    pagination: PaginationMeta
