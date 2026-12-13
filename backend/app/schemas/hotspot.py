from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.common import GeoJsonGeometry, PaginationMeta

VerificationStatusLiteral = Literal[
    'Pending Verification',
    'Field Team Dispatched',
    'Verified Plastic',
    'Natural Debris',
]


class HotspotStatusUpdateRequest(BaseModel):
    verification_status: VerificationStatusLiteral
    changed_by: str = Field(default='operator', min_length=1, max_length=120)
    reason: str | None = Field(default=None, max_length=500)


class HotspotResponse(BaseModel):
    id: UUID
    sector_code: str
    sector_name: str
    state_or_region: str
    basin_id: str
    latitude: float
    longitude: float
    location_geojson: GeoJsonGeometry | None
    segment_geojson: GeoJsonGeometry | None
    estimated_beaching_probability: float
    expected_arrival_window: str
    peak_forecast_hour: int
    risk_category: str
    priority_score: float
    estimated_load_kg_per_km: float
    coastline_length_km: float
    ecological_sensitivity: list[str]
    verification_status: str
    linked_detection_codes: list[str]
    recommended_action: str
    is_synthetic: bool
    updated_at: datetime


class HotspotListResponse(BaseModel):
    items: list[HotspotResponse]
    pagination: PaginationMeta
