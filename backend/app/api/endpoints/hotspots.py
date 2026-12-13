from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.hotspot import (
    HotspotListResponse,
    HotspotResponse,
    HotspotStatusUpdateRequest,
)
from app.services.geospatial_service import geospatial_service

router = APIRouter(prefix='/hotspots', tags=['Coastal Hotspots'])


@router.get('', response_model=HotspotListResponse, summary='List prioritized coastal accumulation risk sectors')
def list_hotspots(
    basin_id: str | None = Query(default=None),
    risk_category: str | None = Query(default=None, description='P1 | P2 | P3'),
    verification_status: str | None = Query(default=None),
    bbox: str | None = Query(default=None, description='min_lon,min_lat,max_lon,max_lat'),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> HotspotListResponse:
    parsed_bbox = None
    if bbox:
        parts = [p.strip() for p in bbox.split(',')]
        if len(parts) != 4:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail='bbox must be formatted as min_lon,min_lat,max_lon,max_lat',
            )
        try:
            parsed_bbox = (float(parts[0]), float(parts[1]), float(parts[2]), float(parts[3]))
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail='bbox coordinates must be numeric.',
            ) from exc

    return geospatial_service.list_hotspots(
        db,
        basin_id=basin_id,
        risk_category=risk_category,
        verification_status=verification_status,
        bbox=parsed_bbox,
        limit=limit,
        offset=offset,
    )


@router.patch(
    '/{hotspot_id}/status',
    response_model=HotspotResponse,
    summary='Update coastal hotspot verification status and record audit history',
)
def update_hotspot_status(
    hotspot_id: str,
    payload: HotspotStatusUpdateRequest,
    db: Session = Depends(get_db),
) -> HotspotResponse:
    return geospatial_service.update_hotspot_status(db, hotspot_id, payload)
