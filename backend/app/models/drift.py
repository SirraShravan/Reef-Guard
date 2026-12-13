import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from geoalchemy2 import Geometry
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.detection import Detection


class DriftRun(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """OpenDrift Lagrangian simulation run associated with a satellite detection."""

    __tablename__ = 'drift_runs'

    run_code: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    detection_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey('detections.id', ondelete='CASCADE'),
        nullable=False,
    )
    opendrift_model: Mapped[str] = mapped_column(
        String(96), nullable=False, default='OpenDrift PlastDrift v2.4'
    )
    windage_factor: Mapped[float] = mapped_column(Float, nullable=False, default=0.015)
    stokes_drift_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    duration_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=120)
    particle_count: Mapped[int] = mapped_column(Integer, nullable=False, default=2500)
    started_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at_utc: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default='completed')
    config_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    results_metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict
    )
    trajectory_geom: Mapped[Any] = mapped_column(
        Geometry(geometry_type='LINESTRING', srid=4326, spatial_index=True),
        nullable=False,
    )
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    detection: Mapped['Detection'] = relationship(back_populates='drift_runs')
    trajectories: Mapped[list['DriftTrajectory']] = relationship(
        back_populates='drift_run',
        cascade='all, delete-orphan',
    )

    __table_args__ = (
        CheckConstraint(
            'windage_factor >= 0.0 AND windage_factor <= 0.2',
            name='ck_drift_runs_windage',
        ),
        CheckConstraint('duration_hours > 0', name='ck_drift_runs_duration'),
        CheckConstraint('particle_count > 0', name='ck_drift_runs_particles'),
        CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'failed')",
            name='ck_drift_runs_status',
        ),
        Index('ix_drift_runs_detection_id', 'detection_id'),
        Index('ix_drift_runs_status', 'status'),
    )


class DriftTrajectory(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Simulated OpenDrift particle position at a forecast timestep.

    Explicitly marked with is_simulated=True to distinguish modeled Lagrangian
    trajectories from observed satellite positions.
    """

    __tablename__ = 'drift_trajectories'

    drift_run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey('drift_runs.id', ondelete='CASCADE'),
        nullable=False,
    )
    particle_id: Mapped[int] = mapped_column(Integer, nullable=False)
    forecast_hour: Mapped[int] = mapped_column(Integer, nullable=False)
    timestamp_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    position_geom: Mapped[Any] = mapped_column(
        Geometry(geometry_type='POINT', srid=4326, spatial_index=True),
        nullable=False,
    )
    particle_status: Mapped[str] = mapped_column(String(32), nullable=False, default='floating')
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    drift_run: Mapped['DriftRun'] = relationship(back_populates='trajectories')

    __table_args__ = (
        UniqueConstraint(
            'drift_run_id',
            'particle_id',
            'forecast_hour',
            name='uq_drift_traj_run_particle_hour',
        ),
        CheckConstraint(
            "particle_status IN ('floating', 'stranding_risk', 'stranded')",
            name='ck_drift_traj_particle_status',
        ),
        Index('ix_drift_traj_run_hour', 'drift_run_id', 'forecast_hour'),
    )
