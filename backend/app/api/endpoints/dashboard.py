from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.common import DashboardSummaryResponse
from app.services.geospatial_service import geospatial_service

router = APIRouter(prefix='/dashboard', tags=['Dashboard'])


@router.get(
    '/summary',
    response_model=DashboardSummaryResponse,
    summary='Get aggregated platform summary & synthetic provenance counts',
)
def get_dashboard_summary(db: Session = Depends(get_db)) -> DashboardSummaryResponse:
    return geospatial_service.get_dashboard_summary(db)
