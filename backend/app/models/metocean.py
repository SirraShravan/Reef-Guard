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
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.basin import Basin


class MetoceanObservation(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Oceanographic & meteorological forcing observation with explicit source and units."""

    __tablename__ = 'metocean_observations'

    basin_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey('basins.id', ondelete='RESTRICT'),
        nullable=False,
    )
    observed_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    location_geom: Mapped[Any] = mapped_column(
        Geometry(geometry_type='POINT', srid=4326, spatial_index=True),
        nullable=False,
    )

    current_speed_ms: Mapped[float] = mapped_column(Float, nullable=False)
    current_speed_unit: Mapped[str] = mapped_column(String(16), nullable=False, default='m/s')
    current_direction_deg: Mapped[float] = mapped_column(Float, nullable=False)

    wind_speed_ms: Mapped[float] = mapped_column(Float, nullable=False)
    wind_speed_unit: Mapped[str] = mapped_column(String(16), nullable=False, default='m/s')
    wind_direction_deg: Mapped[float] = mapped_column(Float, nullable=False)

    wave_height_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    wave_height_unit: Mapped[str] = mapped_column(String(16), nullable=False, default='m')
    stokes_drift_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    stokes_drift_unit: Mapped[str] = mapped_column(String(16), nullable=False, default='m/s')
    sst_c: Mapped[float | None] = mapped_column(Float, nullable=True)
    sst_unit: Mapped[str] = mapped_column(String(16), nullable=False, default='degC')

    source_provider: Mapped[str] = mapped_column(String(64), nullable=False)
    quality_flag: Mapped[str] = mapped_column(String(32), nullable=False, default='good')
    quality_metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict
    )
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    basin: Mapped['Basin'] = relationship(back_populates='metocean_observations')

    __table_args__ = (
        CheckConstraint(
            "source_provider IN ('Copernicus Marine', 'INCOIS', 'ERA5')",
            name='ck_metocean_source_provider',
        ),
        CheckConstraint('current_speed_ms >= 0', name='ck_metocean_current_speed'),
        CheckConstraint(
            'current_direction_deg >= 0 AND current_direction_deg <= 360',
            name='ck_metocean_current_dir',
        ),
        CheckConstraint('wind_speed_ms >= 0', name='ck_metocean_wind_speed'),
        CheckConstraint(
            'wind_direction_deg >= 0 AND wind_direction_deg <= 360',
            name='ck_metocean_wind_dir',
        ),
        CheckConstraint('wave_height_m IS NULL OR wave_height_m >= 0', name='ck_metocean_wave_h'),
        Index('ix_metocean_basin_observed_at', 'basin_id', 'observed_at_utc'),
        Index('ix_metocean_provider', 'source_provider'),
    )
