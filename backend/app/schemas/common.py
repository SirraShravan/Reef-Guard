from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class GeoJsonGeometry(BaseModel):
    type: str
    coordinates: Any


class PaginationMeta(BaseModel):
    total: int
    limit: int
    offset: int


class HealthResponse(BaseModel):
    status: str
    database: str
    postgis_version: str
    timestamp_utc: datetime


class DashboardSummaryResponse(BaseModel):
    total_detections: int
    total_basins: int
    total_coastal_hotspots: int
    completed_drift_runs: int
    synthetic_detections: int
    real_detections: int
    latest_observation_utc: datetime | None
    provenance_notice: str = Field(
        default=(
            'Synthetic demonstration records (is_synthetic=True) and simulated drift '
            'predictions (is_simulated=True) are explicitly separated from real observations.'
        )
    )
