from datetime import datetime
from typing import Any

from pydantic import BaseModel

from app.schemas.common import GeoJsonGeometry


class BasinResponse(BaseModel):
    id: str
    name: str
    center_lon: float
    center_lat: float
    default_zoom: float
    active_pass_label: str | None
    boundary_geojson: GeoJsonGeometry | None
    metadata_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime
