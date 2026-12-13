from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.drift import (
    CreateDriftRunRequest,
    DriftRunDetailResponse,
    DriftRunListResponse,
    DriftRunResponse,
)
from app.services.geospatial_service import geospatial_service

router = APIRouter(prefix='/drift-runs', tags=['OpenDrift Simulations'])


@router.get('', response_model=DriftRunListResponse, summary='List simulated OpenDrift Lagrangian drift runs')
def list_drift_runs(
    basin_id: str | None = Query(default=None),
    detection_id: UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias='status'),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> DriftRunListResponse:
    return geospatial_service.list_drift_runs(
        db,
        basin_id=basin_id,
        detection_id=detection_id,
        status_filter=status_filter,
        limit=limit,
        offset=offset,
    )


@router.post(
    '',
    response_model=DriftRunResponse,
    status_code=status.HTTP_201_CREATED,
    summary='Queue a new OpenDrift Lagrangian simulation run for a detection',
)
def create_drift_run(
    payload: CreateDriftRunRequest,
    db: Session = Depends(get_db),
) -> DriftRunResponse:
    return geospatial_service.create_drift_run(db, payload)


@router.get('/{run_id}', response_model=DriftRunDetailResponse, summary='Get drift run details and simulated particle trajectories')
def get_drift_run(run_id: str, db: Session = Depends(get_db)) -> DriftRunDetailResponse:
    return geospatial_service.get_drift_run(db, run_id)
