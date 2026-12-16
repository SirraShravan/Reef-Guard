"""Coastal Area of Interest (AOI) loader, validator, and marine-context helpers."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import HTTPException, status
from shapely.geometry import Polygon, box


DEFAULT_AOI_PATH = Path(__file__).resolve().parents[2] / 'data' / 'aoi' / 'coastal_aoi.json'


@dataclass(frozen=True)
class CoastalAOI:
    aoi_id: str
    name: str
    region: str
    basin: str
    priority: str
    bbox: tuple[float, float, float, float]
    offshore_marine_bbox: tuple[float, float, float, float]
    estuarine_inland_zones: tuple[str, ...]
    water_regime_notes: str
    intended_research_purpose: str
    overlapping_aois: tuple[dict[str, str], ...]

    @property
    def polygon(self) -> Polygon:
        return box(*self.bbox)

    @property
    def offshore_polygon(self) -> Polygon:
        return box(*self.offshore_marine_bbox)

    @property
    def geojson_geometry(self) -> dict[str, Any]:
        minx, miny, maxx, maxy = self.bbox
        return {
            'type': 'Polygon',
            'coordinates': [
                [
                    [minx, miny],
                    [maxx, miny],
                    [maxx, maxy],
                    [minx, maxy],
                    [minx, miny],
                ]
            ],
        }

    @property
    def offshore_geojson_geometry(self) -> dict[str, Any]:
        minx, miny, maxx, maxy = self.offshore_marine_bbox
        return {
            'type': 'Polygon',
            'coordinates': [
                [
                    [minx, miny],
                    [maxx, miny],
                    [maxx, maxy],
                    [minx, maxy],
                    [minx, miny],
                ]
            ],
        }


def _validate_bbox(raw: Any, label: str) -> tuple[float, float, float, float]:
    if not isinstance(raw, list) or len(raw) != 4:
        raise ValueError(f'{label} must be a 4-element [min_lon, min_lat, max_lon, max_lat] list.')
    min_lon, min_lat, max_lon, max_lat = (float(x) for x in raw)
    if not (-180.0 <= min_lon < max_lon <= 180.0):
        raise ValueError(f'{label} has invalid longitude bounds: {raw}')
    if not (-90.0 <= min_lat < max_lat <= 90.0):
        raise ValueError(f'{label} has invalid latitude bounds: {raw}')
    return (min_lon, min_lat, max_lon, max_lat)


def load_coastal_aois(aoi_path: Path | None = None) -> list[CoastalAOI]:
    path = aoi_path or DEFAULT_AOI_PATH
    if not path.exists():
        raise FileNotFoundError(f'Coastal AOI config not found: {path}')
    raw = json.loads(path.read_text(encoding='utf-8'))
    items = raw.get('aois')
    if not isinstance(items, list) or not items:
        raise ValueError('coastal_aoi.json must contain a non-empty "aois" array.')

    seen_ids: set[str] = set()
    aois: list[CoastalAOI] = []
    for entry in items:
        aoi_id = str(entry.get('aoi_id') or '').strip()
        if not aoi_id:
            raise ValueError('Coastal AOI entry missing aoi_id.')
        if aoi_id in seen_ids:
            raise ValueError(f'Duplicate coastal AOI id: {aoi_id}')
        seen_ids.add(aoi_id)

        bbox = _validate_bbox(entry.get('bbox'), f'{aoi_id}.bbox')
        offshore_bbox = _validate_bbox(
            entry.get('offshore_marine_bbox'),
            f'{aoi_id}.offshore_marine_bbox',
        )
        if not box(*bbox).intersects(box(*offshore_bbox)):
            raise ValueError(f'{aoi_id}.offshore_marine_bbox does not intersect {aoi_id}.bbox')

        aois.append(
            CoastalAOI(
                aoi_id=aoi_id,
                name=str(entry.get('name') or aoi_id),
                region=str(entry.get('region') or ''),
                basin=str(entry.get('basin') or 'Bay of Bengal'),
                priority=str(entry.get('priority') or 'medium'),
                bbox=bbox,
                offshore_marine_bbox=offshore_bbox,
                estuarine_inland_zones=tuple(
                    str(z) for z in (entry.get('estuarine_inland_zones') or [])
                ),
                water_regime_notes=str(entry.get('water_regime_notes') or ''),
                intended_research_purpose=str(entry.get('intended_research_purpose') or ''),
                overlapping_aois=tuple(
                    dict(o) for o in (entry.get('overlapping_aois') or []) if isinstance(o, dict)
                ),
            )
        )
    return aois


class CoastalAOIService:
    def __init__(self, aoi_path: Path | None = None) -> None:
        self._aoi_path = aoi_path

    def list_aois(self) -> list[CoastalAOI]:
        return load_coastal_aois(self._aoi_path)

    def get_aoi(self, aoi_id: str) -> CoastalAOI:
        for aoi in self.list_aois():
            if aoi.aoi_id == aoi_id:
                return aoi
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Coastal AOI '{aoi_id}' not found.",
        )


coastal_aoi_service = CoastalAOIService()
