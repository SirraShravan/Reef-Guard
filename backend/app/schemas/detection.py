from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel

from app.schemas.common import GeoJsonGeometry, PaginationMeta


class SpectralBandOut(BaseModel):
    band_name: str
    wavelength_nm: int | None
    observed_value: float
    plastic_ref_value: float | None
    seaweed_ref_value: float | None
    unit: str
    fdi: float | None
    ndvi: float | None
    ndwi: float | None


class DetectionResponse(BaseModel):
    id: UUID
    external_code: str
    name: str
    basin_id: str
    model_version_id: UUID
    detected_at_utc: datetime
    latitude: float
    longitude: float
    location_geojson: GeoJsonGeometry | None
    boundary_geojson: GeoJsonGeometry | None
    detection_class: str
    confidence_score: float
    class_probabilities: dict[str, float]
    estimated_area_m2: float
    estimated_mass_kg: float
    satellite_source: str
    processing_status: str
    is_synthetic: bool
    provenance: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class DetectionDetailResponse(DetectionResponse):
    spectral_measurements: list[SpectralBandOut]


class DetectionListResponse(BaseModel):
    items: list[DetectionResponse]
    pagination: PaginationMeta
