from typing import TYPE_CHECKING, Any

from geoalchemy2 import Geometry
from sqlalchemy import CheckConstraint, Float, Index, JSON, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.detection import Detection
    from app.models.hotspot import CoastalHotspot
    from app.models.metocean import MetoceanObservation


class Basin(Base, TimestampMixin):
    __tablename__ = 'basins'

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False, unique=True)
    center_lon: Mapped[float] = mapped_column(Float, nullable=False)
    center_lat: Mapped[float] = mapped_column(Float, nullable=False)
    default_zoom: Mapped[float] = mapped_column(Float, nullable=False, default=5.8)
    boundary_geom: Mapped[Any] = mapped_column(
        Geometry(geometry_type='MULTIPOLYGON', srid=4326, spatial_index=True),
        nullable=False,
    )
    active_pass_label: Mapped[str | None] = mapped_column(String(160), nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    detections: Mapped[list['Detection']] = relationship(
        back_populates='basin',
        cascade='all, delete-orphan',
    )
    metocean_observations: Mapped[list['MetoceanObservation']] = relationship(
        back_populates='basin',
        cascade='all, delete-orphan',
    )
    coastal_hotspots: Mapped[list['CoastalHotspot']] = relationship(
        back_populates='basin',
        cascade='all, delete-orphan',
    )

    __table_args__ = (
        CheckConstraint('center_lon >= -180 AND center_lon <= 180', name='ck_basins_center_lon'),
        CheckConstraint('center_lat >= -90 AND center_lat <= 90', name='ck_basins_center_lat'),
        Index('ix_basins_name', 'name'),
    )
