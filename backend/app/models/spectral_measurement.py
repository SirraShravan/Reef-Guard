import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.detection import Detection
    from app.models.satellite_scene import SatelliteScene


class SpectralMeasurement(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = 'spectral_measurements'

    detection_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey('detections.id', ondelete='CASCADE'),
        nullable=False,
    )
    scene_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey('satellite_scenes.id', ondelete='SET NULL'),
        nullable=True,
    )
    band_name: Mapped[str] = mapped_column(String(24), nullable=False)
    wavelength_nm: Mapped[int | None] = mapped_column(Integer, nullable=True)
    observed_value: Mapped[float] = mapped_column(Float, nullable=False)
    plastic_ref_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    seaweed_ref_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    unit: Mapped[str] = mapped_column(String(32), nullable=False, default='reflectance_sr-1')
    fdi: Mapped[float | None] = mapped_column(Float, nullable=True)
    ndvi: Mapped[float | None] = mapped_column(Float, nullable=True)
    ndwi: Mapped[float | None] = mapped_column(Float, nullable=True)
    measured_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    detection: Mapped['Detection'] = relationship(back_populates='spectral_measurements')
    scene: Mapped['SatelliteScene | None'] = relationship(back_populates='spectral_measurements')

    __table_args__ = (
        UniqueConstraint(
            'detection_id', 'band_name', name='uq_spectral_measurements_det_band'
        ),
        Index('ix_spectral_measurements_detection_id', 'detection_id'),
    )
