from datetime import datetime
from typing import TYPE_CHECKING, Any

from geoalchemy2 import Geometry
from sqlalchemy import CheckConstraint, DateTime, Float, Index, JSON, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.detection import DetectionSource
    from app.models.spectral_measurement import SpectralMeasurement


class SatelliteScene(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = 'satellite_scenes'

    scene_identifier: Mapped[str] = mapped_column(String(160), nullable=False, unique=True)
    sensor: Mapped[str] = mapped_column(String(64), nullable=False)
    platform: Mapped[str] = mapped_column(String(64), nullable=False)
    acquired_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    cloud_cover_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    processing_level: Mapped[str] = mapped_column(String(32), nullable=False, default='L2A')
    footprint_geom: Mapped[Any] = mapped_column(
        Geometry(geometry_type='POLYGON', srid=4326, spatial_index=True),
        nullable=False,
    )
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    detection_sources: Mapped[list['DetectionSource']] = relationship(
        back_populates='scene',
        cascade='all, delete-orphan',
    )
    spectral_measurements: Mapped[list['SpectralMeasurement']] = relationship(
        back_populates='scene',
    )

    __table_args__ = (
        CheckConstraint(
            "sensor IN ('Sentinel-2 MSI', 'Sentinel-1 SAR')",
            name='ck_satellite_scenes_sensor',
        ),
        CheckConstraint(
            'cloud_cover_pct IS NULL OR (cloud_cover_pct >= 0 AND cloud_cover_pct <= 100)',
            name='ck_satellite_scenes_cloud_cover',
        ),
        Index('ix_satellite_scenes_acquired_at', 'acquired_at_utc'),
        Index('ix_satellite_scenes_sensor', 'sensor'),
    )
