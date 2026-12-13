from datetime import datetime
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.basin import Basin
from app.models.detection import Detection
from app.models.drift import DriftRun
from app.models.hotspot import CoastalHotspot
from app.models.metocean import MetoceanObservation
from app.repositories.basin_repo import BasinRepository
from app.repositories.dashboard_repo import DashboardRepository
from app.repositories.detection_repo import DetectionRepository
from app.repositories.drift_repo import DriftRepository
from app.repositories.environment_repo import EnvironmentRepository
from app.repositories.hotspot_repo import HotspotRepository
from app.repositories.spatial import geom_to_geojson
from app.schemas.basin import BasinResponse
from app.schemas.common import DashboardSummaryResponse, PaginationMeta
from app.schemas.detection import (
    DetectionDetailResponse,
    DetectionListResponse,
    DetectionResponse,
    SpectralBandOut,
)
from app.schemas.drift import (
    CreateDriftRunRequest,
    DriftRunDetailResponse,
    DriftRunListResponse,
    DriftRunResponse,
    DriftTrajectoryPointOut,
)
from app.schemas.environment import EnvironmentListResponse, EnvironmentObservationResponse
from app.schemas.hotspot import (
    HotspotListResponse,
    HotspotResponse,
    HotspotStatusUpdateRequest,
)

_basin_repo = BasinRepository()
_detection_repo = DetectionRepository()
_hotspot_repo = HotspotRepository()
_env_repo = EnvironmentRepository()
_drift_repo = DriftRepository()
_dashboard_repo = DashboardRepository()


def _to_basin_response(b: Basin) -> BasinResponse:
    return BasinResponse(
        id=b.id,
        name=b.name,
        center_lon=b.center_lon,
        center_lat=b.center_lat,
        default_zoom=b.default_zoom,
        active_pass_label=b.active_pass_label,
        boundary_geojson=geom_to_geojson(b.boundary_geom),
        metadata_json=b.metadata_json,
        created_at=b.created_at,
        updated_at=b.updated_at,
    )


def _to_detection_response(d: Detection) -> DetectionResponse:
    return DetectionResponse(
        id=d.id,
        external_code=d.external_code,
        name=d.name,
        basin_id=d.basin_id,
        model_version_id=d.model_version_id,
        detected_at_utc=d.detected_at_utc,
        latitude=d.latitude,
        longitude=d.longitude,
        location_geojson=geom_to_geojson(d.location_geom),
        boundary_geojson=geom_to_geojson(d.boundary_geom),
        detection_class=d.detection_class,
        confidence_score=d.confidence_score,
        class_probabilities=d.class_probabilities_json,
        estimated_area_m2=d.estimated_area_m2,
        estimated_mass_kg=d.estimated_mass_kg,
        satellite_source=d.satellite_source,
        processing_status=d.processing_status,
        is_synthetic=d.is_synthetic,
        provenance=d.provenance_json,
        created_at=d.created_at,
        updated_at=d.updated_at,
    )


def _to_hotspot_response(h: CoastalHotspot) -> HotspotResponse:
    return HotspotResponse(
        id=h.id,
        sector_code=h.sector_code,
        sector_name=h.sector_name,
        state_or_region=h.state_or_region,
        basin_id=h.basin_id,
        latitude=h.latitude,
        longitude=h.longitude,
        location_geojson=geom_to_geojson(h.location_geom),
        segment_geojson=geom_to_geojson(h.segment_geom),
        estimated_beaching_probability=h.estimated_beaching_probability,
        expected_arrival_window=h.expected_arrival_window,
        peak_forecast_hour=h.peak_forecast_hour,
        risk_category=h.risk_category,
        priority_score=h.priority_score,
        estimated_load_kg_per_km=h.estimated_load_kg_per_km,
        coastline_length_km=h.coastline_length_km,
        ecological_sensitivity=h.ecological_sensitivity,
        verification_status=h.verification_status,
        linked_detection_codes=h.linked_detection_codes,
        recommended_action=h.recommended_action,
        is_synthetic=h.is_synthetic,
        updated_at=h.updated_at,
    )


def _to_environment_response(obs: MetoceanObservation) -> EnvironmentObservationResponse:
    return EnvironmentObservationResponse(
        id=obs.id,
        basin_id=obs.basin_id,
        observed_at_utc=obs.observed_at_utc,
        latitude=obs.latitude,
        longitude=obs.longitude,
        location_geojson=geom_to_geojson(obs.location_geom),
        current_speed_ms=obs.current_speed_ms,
        current_speed_unit=obs.current_speed_unit,
        current_direction_deg=obs.current_direction_deg,
        wind_speed_ms=obs.wind_speed_ms,
        wind_speed_unit=obs.wind_speed_unit,
        wind_direction_deg=obs.wind_direction_deg,
        wave_height_m=obs.wave_height_m,
        wave_height_unit=obs.wave_height_unit,
        stokes_drift_ms=obs.stokes_drift_ms,
        stokes_drift_unit=obs.stokes_drift_unit,
        sst_c=obs.sst_c,
        sst_unit=obs.sst_unit,
        source_provider=obs.source_provider,
        quality_flag=obs.quality_flag,
        quality_metadata=obs.quality_metadata_json,
        is_synthetic=obs.is_synthetic,
    )


def _to_drift_run_response(r: DriftRun) -> DriftRunResponse:
    return DriftRunResponse(
        id=r.id,
        run_code=r.run_code,
        detection_id=r.detection_id,
        opendrift_model=r.opendrift_model,
        windage_factor=r.windage_factor,
        stokes_drift_enabled=r.stokes_drift_enabled,
        duration_hours=r.duration_hours,
        particle_count=r.particle_count,
        started_at_utc=r.started_at_utc,
        completed_at_utc=r.completed_at_utc,
        status=r.status,
        config=r.config_json,
        results_metadata=r.results_metadata_json,
        trajectory_geojson=geom_to_geojson(r.trajectory_geom),
        is_synthetic=r.is_synthetic,
    )


class GeospatialService:
    def get_dashboard_summary(self, db: Session) -> DashboardSummaryResponse:
        metrics = _dashboard_repo.get_summary_metrics(db)
        return DashboardSummaryResponse(**metrics)

    def list_basins(self, db: Session) -> list[BasinResponse]:
        return [_to_basin_response(b) for b in _basin_repo.list_all(db)]

    def get_basin(self, db: Session, basin_id: str) -> BasinResponse:
        basin = _basin_repo.get_by_id(db, basin_id)
        if basin is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Basin '{basin_id}' not found.",
            )
        return _to_basin_response(basin)

    def list_detections(
        self,
        db: Session,
        *,
        basin_id: str | None = None,
        min_confidence: float | None = None,
        detection_class: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        bbox: tuple[float, float, float, float] | None = None,
        near_lat: float | None = None,
        near_lon: float | None = None,
        radius_km: float | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> DetectionListResponse:
        items, total = _detection_repo.list_filtered(
            db,
            basin_id=basin_id,
            min_confidence=min_confidence,
            detection_class=detection_class,
            date_from=date_from,
            date_to=date_to,
            bbox=bbox,
            near_lat=near_lat,
            near_lon=near_lon,
            radius_km=radius_km,
            limit=limit,
            offset=offset,
        )
        return DetectionListResponse(
            items=[_to_detection_response(d) for d in items],
            pagination=PaginationMeta(total=total, limit=limit, offset=offset),
        )

    def get_detection(self, db: Session, detection_id: str) -> DetectionDetailResponse:
        det = _detection_repo.get_by_id_or_code(db, detection_id)
        if det is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Detection '{detection_id}' not found.",
            )
        base = _to_detection_response(det)
        return DetectionDetailResponse(
            **base.model_dump(),
            spectral_measurements=[
                SpectralBandOut(
                    band_name=s.band_name,
                    wavelength_nm=s.wavelength_nm,
                    observed_value=s.observed_value,
                    plastic_ref_value=s.plastic_ref_value,
                    seaweed_ref_value=s.seaweed_ref_value,
                    unit=s.unit,
                    fdi=s.fdi,
                    ndvi=s.ndvi,
                    ndwi=s.ndwi,
                )
                for s in det.spectral_measurements
            ],
        )

    def list_hotspots(
        self,
        db: Session,
        *,
        basin_id: str | None = None,
        risk_category: str | None = None,
        verification_status: str | None = None,
        bbox: tuple[float, float, float, float] | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> HotspotListResponse:
        items, total = _hotspot_repo.list_filtered(
            db,
            basin_id=basin_id,
            risk_category=risk_category,
            verification_status=verification_status,
            bbox=bbox,
            limit=limit,
            offset=offset,
        )
        return HotspotListResponse(
            items=[_to_hotspot_response(h) for h in items],
            pagination=PaginationMeta(total=total, limit=limit, offset=offset),
        )

    def list_environment(
        self,
        db: Session,
        *,
        basin_id: str | None = None,
        source_provider: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> EnvironmentListResponse:
        items, total = _env_repo.list_filtered(
            db,
            basin_id=basin_id,
            source_provider=source_provider,
            date_from=date_from,
            date_to=date_to,
            limit=limit,
            offset=offset,
        )
        return EnvironmentListResponse(
            items=[_to_environment_response(o) for o in items],
            pagination=PaginationMeta(total=total, limit=limit, offset=offset),
        )

    def list_drift_runs(
        self,
        db: Session,
        *,
        basin_id: str | None = None,
        detection_id: UUID | None = None,
        status_filter: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> DriftRunListResponse:
        items, total = _drift_repo.list_filtered(
            db,
            basin_id=basin_id,
            detection_id=detection_id,
            status=status_filter,
            limit=limit,
            offset=offset,
        )
        return DriftRunListResponse(
            items=[_to_drift_run_response(r) for r in items],
            pagination=PaginationMeta(total=total, limit=limit, offset=offset),
        )

    def get_drift_run(self, db: Session, run_id: str) -> DriftRunDetailResponse:
        run = _drift_repo.get_by_id_or_code(db, run_id)
        if run is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Drift run '{run_id}' not found.",
            )
        base = _to_drift_run_response(run)
        return DriftRunDetailResponse(
            **base.model_dump(),
            trajectories=[
                DriftTrajectoryPointOut(
                    particle_id=t.particle_id,
                    forecast_hour=t.forecast_hour,
                    timestamp_utc=t.timestamp_utc,
                    latitude=t.latitude,
                    longitude=t.longitude,
                    position_geojson=geom_to_geojson(t.position_geom),
                    particle_status=t.particle_status,
                    is_simulated=t.is_simulated,
                )
                for t in run.trajectories
            ],
        )

    def update_hotspot_status(
        self,
        db: Session,
        hotspot_id: str,
        payload: HotspotStatusUpdateRequest,
    ) -> HotspotResponse:
        hotspot = _hotspot_repo.get_by_id_or_code(db, hotspot_id)
        if hotspot is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Coastal hotspot '{hotspot_id}' not found.",
            )
        updated = _hotspot_repo.update_verification_status(
            db,
            hotspot,
            new_status=payload.verification_status,
            changed_by=payload.changed_by,
            reason=payload.reason,
        )
        return _to_hotspot_response(updated)

    def create_drift_run(
        self,
        db: Session,
        payload: CreateDriftRunRequest,
    ) -> DriftRunResponse:
        detection = _detection_repo.get_by_id_or_code(db, payload.detection_id)
        if detection is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Detection '{payload.detection_id}' not found.",
            )
        run = _drift_repo.create_pending_run(
            db,
            detection=detection,
            duration_hours=payload.duration_hours,
            particle_count=payload.particle_count,
            windage_factor=payload.windage_percent / 100.0,
            stokes_drift_enabled=payload.stokes_drift_enabled,
        )
        return _to_drift_run_response(run)


geospatial_service = GeospatialService()
