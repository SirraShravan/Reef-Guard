from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.detection import DetectionDetailResponse, DetectionListResponse
from app.services.geospatial_service import geospatial_service

router = APIRouter(prefix='/detections', tags=['Detections'])


def _parse_bbox(bbox_str: str | None) -> tuple[float, float, float, float] | None:
    if not bbox_str:
        return None
    parts = [p.strip() for p in bbox_str.split(',')]
    if len(parts) != 4:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail='bbox must be formatted as min_lon,min_lat,max_lon,max_lat',
        )
    try:
        min_lon, min_lat, max_lon, max_lat = (float(p) for p in parts)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail='bbox coordinates must be numeric.',
        ) from exc
    return min_lon, min_lat, max_lon, max_lat


@router.get('', response_model=DetectionListResponse, summary='List candidate debris detections with spatial & attribute filters')
def list_detections(
    basin_id: str | None = Query(default=None, description='Filter by marine basin ID'),
    min_confidence: float | None = Query(default=None, ge=0.0, le=1.0),
    detection_class: str | None = Query(default=None, description='plastic | seaweed | foam | wave_glint'),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    bbox: str | None = Query(default=None, description='min_lon,min_lat,max_lon,max_lat (SRID 4326)'),
    near_lat: float | None = Query(default=None, ge=-90.0, le=90.0),
    near_lon: float | None = Query(default=None, ge=-180.0, le=180.0),
    radius_km: float | None = Query(default=None, gt=0.0, le=2000.0),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> DetectionListResponse:
    parsed_bbox = _parse_bbox(bbox)
    return geospatial_service.list_detections(
        db,
        basin_id=basin_id,
        min_confidence=min_confidence,
        detection_class=detection_class,
        date_from=date_from,
        date_to=date_to,
        bbox=parsed_bbox,
        near_lat=near_lat,
        near_lon=near_lon,
        radius_km=radius_km,
        limit=limit,
        offset=offset,
    )


@router.get('/{detection_id}', response_model=DetectionDetailResponse, summary='Get detection details by UUID or external_code')
def get_detection(detection_id: str, db: Session = Depends(get_db)) -> DetectionDetailResponse:
    return geospatial_service.get_detection(db, detection_id)
