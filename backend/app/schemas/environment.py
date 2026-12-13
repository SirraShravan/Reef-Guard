from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel

from app.schemas.common import GeoJsonGeometry, PaginationMeta


class EnvironmentObservationResponse(BaseModel):
    id: UUID
    basin_id: str
    observed_at_utc: datetime
    latitude: float
    longitude: float
    location_geojson: GeoJsonGeometry | None
    current_speed_ms: float
    current_speed_unit: str
    current_direction_deg: float
    wind_speed_ms: float
    wind_speed_unit: str
    wind_direction_deg: float
    wave_height_m: float | None
    wave_height_unit: str
    stokes_drift_ms: float | None
    stokes_drift_unit: str
    sst_c: float | None
    sst_unit: str
    source_provider: str
    quality_flag: str
    quality_metadata: dict[str, Any]
    is_synthetic: bool


class EnvironmentListResponse(BaseModel):
    items: list[EnvironmentObservationResponse]
    pagination: PaginationMeta
