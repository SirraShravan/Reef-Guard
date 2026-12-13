from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.basin import BasinResponse
from app.services.geospatial_service import geospatial_service

router = APIRouter(prefix='/basins', tags=['Basins'])


@router.get('', response_model=list[BasinResponse], summary='List marine AOI basins')
def list_basins(db: Session = Depends(get_db)) -> list[BasinResponse]:
    return geospatial_service.list_basins(db)


@router.get('/{basin_id}', response_model=BasinResponse, summary='Get a single marine basin by ID')
def get_basin(basin_id: str, db: Session = Depends(get_db)) -> BasinResponse:
    return geospatial_service.get_basin(db, basin_id)
