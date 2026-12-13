from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.environment import EnvironmentListResponse
from app.services.geospatial_service import geospatial_service

router = APIRouter(prefix='/environment', tags=['Met-Ocean Environment'])


@router.get('', response_model=EnvironmentListResponse, summary='List met-ocean forcing observations with explicit units')
def list_environment_observations(
    basin_id: str | None = Query(default=None),
    source_provider: str | None = Query(default=None, description='Copernicus Marine | INCOIS | ERA5'),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> EnvironmentListResponse:
    return geospatial_service.list_environment(
        db,
        basin_id=basin_id,
        source_provider=source_provider,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )
