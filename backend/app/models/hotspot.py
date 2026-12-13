import uuid
from datetime import datetime, timezone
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
    Text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.basin import Basin


class CoastalHotspot(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Prioritized coastal accumulation risk sector.

    Note: estimated_beaching_probability and estimated_load_kg_per_km represent
    modeled OpenDrift stranding risk estimates, not measured field plastic concentrations.
    """

    __tablename__ = 'coastal_hotspots'

    sector_code: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    sector_name: Mapped[str] = mapped_column(String(200), nullable=False)
    state_or_region: Mapped[str] = mapped_column(String(120), nullable=False)
    basin_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey('basins.id', ondelete='RESTRICT'),
        nullable=False,
    )
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    location_geom: Mapped[Any] = mapped_column(
        Geometry(geometry_type='POINT', srid=4326, spatial_index=True),
        nullable=False,
    )
    segment_geom: Mapped[Any] = mapped_column(
        Geometry(geometry_type='LINESTRING', srid=4326, spatial_index=True),
        nullable=False,
    )
    estimated_beaching_probability: Mapped[float] = mapped_column(Float, nullable=False)
    expected_arrival_window: Mapped[str] = mapped_column(String(64), nullable=False)
    peak_forecast_hour: Mapped[int] = mapped_column(Integer, nullable=False)
    risk_category: Mapped[str] = mapped_column(String(16), nullable=False)
    priority_score: Mapped[float] = mapped_column(Float, nullable=False)
    estimated_load_kg_per_km: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    coastline_length_km: Mapped[float] = mapped_column(Float, nullable=False)
    ecological_sensitivity: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    verification_status: Mapped[str] = mapped_column(
        String(48), nullable=False, default='Pending Verification'
    )
    linked_detection_codes: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    recommended_action: Mapped[str] = mapped_column(Text, nullable=False)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    basin: Mapped['Basin'] = relationship(back_populates='coastal_hotspots')
    status_history: Mapped[list['HotspotStatusHistory']] = relationship(
        back_populates='hotspot',
        cascade='all, delete-orphan',
        order_by='HotspotStatusHistory.changed_at_utc.desc()',
    )

    __table_args__ = (
        CheckConstraint(
            'estimated_beaching_probability >= 0.0 AND estimated_beaching_probability <= 1.0',
            name='ck_coastal_hotspots_prob',
        ),
        CheckConstraint(
            "risk_category IN ('P1', 'P2', 'P3')",
            name='ck_coastal_hotspots_risk_cat',
        ),
        CheckConstraint(
            "verification_status IN ('Pending Verification', 'Field Team Dispatched', 'Verified Plastic', 'Natural Debris')",
            name='ck_coastal_hotspots_verif_status',
        ),
        CheckConstraint('priority_score >= 0.0', name='ck_coastal_hotspots_priority'),
        Index('ix_coastal_hotspots_basin_risk', 'basin_id', 'risk_category'),
        Index('ix_coastal_hotspots_status', 'verification_status'),
    )


class HotspotStatusHistory(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = 'hotspot_status_history'

    hotspot_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey('coastal_hotspots.id', ondelete='CASCADE'),
        nullable=False,
    )
    previous_status: Mapped[str | None] = mapped_column(String(48), nullable=True)
    new_status: Mapped[str] = mapped_column(String(48), nullable=False)
    changed_by: Mapped[str] = mapped_column(String(120), nullable=False, default='system')
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    changed_at_utc: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    hotspot: Mapped['CoastalHotspot'] = relationship(back_populates='status_history')

    __table_args__ = (
        Index('ix_hotspot_status_history_hotspot_id', 'hotspot_id', 'changed_at_utc'),
    )
