from datetime import datetime, timezone
from uuid import UUID, uuid4

from geoalchemy2.elements import WKTElement
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models.detection import Detection
from app.models.drift import DriftRun


class DriftRepository:
    def list_filtered(
        self,
        db: Session,
        *,
        basin_id: str | None = None,
        detection_id: UUID | None = None,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[DriftRun], int]:
        stmt = select(DriftRun)
        count_stmt = select(func.count(DriftRun.id))

        if basin_id:
            stmt = stmt.join(Detection, DriftRun.detection_id == Detection.id).where(
                Detection.basin_id == basin_id
            )
            count_stmt = count_stmt.join(Detection, DriftRun.detection_id == Detection.id).where(
                Detection.basin_id == basin_id
            )
        if detection_id is not None:
            stmt = stmt.where(DriftRun.detection_id == detection_id)
            count_stmt = count_stmt.where(DriftRun.detection_id == detection_id)
        if status:
            stmt = stmt.where(DriftRun.status == status)
            count_stmt = count_stmt.where(DriftRun.status == status)

        total = int(db.scalar(count_stmt) or 0)
        items = list(
            db.scalars(
                stmt.order_by(DriftRun.started_at_utc.desc()).limit(limit).offset(offset)
            ).all()
        )
        return items, total

    def get_by_id_or_code(self, db: Session, identifier: str) -> DriftRun | None:
        try:
            uid = UUID(identifier)
            stmt = (
                select(DriftRun)
                .options(selectinload(DriftRun.trajectories))
                .where(DriftRun.id == uid)
            )
        except ValueError:
            stmt = (
                select(DriftRun)
                .options(selectinload(DriftRun.trajectories))
                .where(DriftRun.run_code == identifier)
            )
        return db.scalar(stmt)

    def create_pending_run(
        self,
        db: Session,
        *,
        detection: Detection,
        duration_hours: int,
        particle_count: int,
        windage_factor: float,
        stokes_drift_enabled: bool,
    ) -> DriftRun:
        now = datetime.now(timezone.utc)
        short_hex = uuid4().hex[:6].upper()
        run_code = f'OD-{now.strftime("%Y%m%d")}-{short_hex}'

        # Zero-displacement anchor LineString at detection origin (no fabricated trajectory)
        lon = detection.longitude
        lat = detection.latitude
        anchor_geom = WKTElement(f'LINESTRING ({lon} {lat}, {lon} {lat})', srid=4326)

        run = DriftRun(
            run_code=run_code,
            detection_id=detection.id,
            opendrift_model='OpenDrift PlastDrift v2.4',
            windage_factor=windage_factor,
            stokes_drift_enabled=stokes_drift_enabled,
            duration_hours=duration_hours,
            particle_count=particle_count,
            started_at_utc=now,
            completed_at_utc=None,
            status='queued',
            config_json={
                'windage_factor': windage_factor,
                'stokes_drift_enabled': stokes_drift_enabled,
                'duration_hours': duration_hours,
                'particle_count': particle_count,
            },
            results_metadata_json={
                'is_simulated': True,
                'simulation_executed': False,
                'lifecycle_state': 'pending',
                'note': 'Queued for OpenDrift execution; no simulated particle trajectories generated yet.',
            },
            trajectory_geom=anchor_geom,
            is_synthetic=detection.is_synthetic,
        )
        db.add(run)
        db.commit()
        db.refresh(run)
        return run
