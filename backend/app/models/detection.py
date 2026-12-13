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
    JSON,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.basin import Basin
    from app.models.drift import DriftRun
    from app.models.model_version import ModelVersion
    from app.models.satellite_scene import SatelliteScene
    from app.models.spectral_measurement import SpectralMeasurement


class Detection(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Candidate floating marine debris aggregation detected from satellite imagery.

    Note: Satellite detections represent potential floating debris aggregations
    (e.g., mixed plastic, macroalgae, or foam), not individual plastic objects
    or confirmed polymer identification.
    """

    __tablename__ = 'detections'

    external_code: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    basin_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey('basins.id', ondelete='RESTRICT'),
        nullable=False,
    )
    model_version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey('model_versions.id', ondelete='RESTRICT'),
        nullable=False,
    )
    detected_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    location_geom: Mapped[Any] = mapped_column(
        Geometry(geometry_type='POINT', srid=4326, spatial_index=True),
        nullable=False,
    )
    boundary_geom: Mapped[Any] = mapped_column(
        Geometry(geometry_type='POLYGON', srid=4326, spatial_index=True),
        nullable=False,
    )
    detection_class: Mapped[str] = mapped_column(String(32), nullable=False)
    confidence_score: Mapped[float] = mapped_column(Float, nullable=False)
    class_probabilities_json: Mapped[dict[str, float]] = mapped_column(
        JSON, nullable=False, default=dict
    )
    estimated_area_m2: Mapped[float] = mapped_column(Float, nullable=False)
    estimated_mass_kg: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    satellite_source: Mapped[str] = mapped_column(String(64), nullable=False)
    processing_status: Mapped[str] = mapped_column(String(48), nullable=False, default='validated')
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    provenance_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    basin: Mapped['Basin'] = relationship(back_populates='detections')
    model_version: Mapped['ModelVersion'] = relationship(back_populates='detections')
    sources: Mapped[list['DetectionSource']] = relationship(
        back_populates='detection',
        cascade='all, delete-orphan',
    )
    spectral_measurements: Mapped[list['SpectralMeasurement']] = relationship(
        back_populates='detection',
        cascade='all, delete-orphan',
    )
    drift_runs: Mapped[list['DriftRun']] = relationship(
        back_populates='detection',
        cascade='all, delete-orphan',
    )

    __table_args__ = (
        CheckConstraint(
            "detection_class IN ('plastic', 'seaweed', 'foam', 'wave_glint')",
            name='ck_detections_class',
        ),
        CheckConstraint(
            'confidence_score >= 0.0 AND confidence_score <= 1.0',
            name='ck_detections_confidence',
        ),
        CheckConstraint('estimated_area_m2 >= 0.0', name='ck_detections_area'),
        CheckConstraint('estimated_mass_kg >= 0.0', name='ck_detections_mass'),
        CheckConstraint('latitude >= -90 AND latitude <= 90', name='ck_detections_lat'),
        CheckConstraint('longitude >= -180 AND longitude <= 180', name='ck_detections_lon'),
        Index('ix_detections_basin_detected_at', 'basin_id', 'detected_at_utc'),
        Index('ix_detections_class_conf', 'detection_class', 'confidence_score'),
    )


class DetectionSource(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = 'detection_sources'

    detection_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey('detections.id', ondelete='CASCADE'),
        nullable=False,
    )
    scene_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey('satellite_scenes.id', ondelete='RESTRICT'),
        nullable=False,
    )
    sensor_role: Mapped[str] = mapped_column(String(32), nullable=False, default='primary')
    contribution_weight: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)

    detection: Mapped['Detection'] = relationship(back_populates='sources')
    scene: Mapped['SatelliteScene'] = relationship(back_populates='detection_sources')

    __table_args__ = (
        UniqueConstraint('detection_id', 'scene_id', name='uq_detection_sources_det_scene'),
        CheckConstraint(
            'contribution_weight >= 0.0 AND contribution_weight <= 1.0',
            name='ck_detection_sources_weight',
        ),
        Index('ix_detection_sources_detection_id', 'detection_id'),
        Index('ix_detection_sources_scene_id', 'scene_id'),
    )
