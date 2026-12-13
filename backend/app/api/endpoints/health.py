from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.database import get_db, verify_postgis_extension
from app.schemas.common import HealthResponse

router = APIRouter(tags=['Health'])


@router.get('/health', response_model=HealthResponse, summary='Verify API, PostgreSQL & PostGIS health')
def health_check(db: Session = Depends(get_db)) -> HealthResponse:
    try:
        postgis_version = verify_postgis_extension(db)
        return HealthResponse(
            status='ok',
            database='connected',
            postgis_version=postgis_version,
            timestamp_utc=datetime.now(timezone.utc),
        )
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail='Database or PostGIS health check failed.',
        ) from exc
