from datetime import datetime
from uuid import UUID

from geoalchemy2 import Geography
from geoalchemy2.functions import ST_DWithin, ST_Intersects, ST_MakeEnvelope, ST_MakePoint, ST_SetSRID
from sqlalchemy import cast, func, select
from sqlalchemy.orm import Session, selectinload

from app.models.detection import Detection


class DetectionRepository:
    def list_filtered(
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
    ) -> tuple[list[Detection], int]:
        filters = []
        if basin_id:
            filters.append(Detection.basin_id == basin_id)
        if min_confidence is not None:
            filters.append(Detection.confidence_score >= min_confidence)
        if detection_class:
            filters.append(Detection.detection_class == detection_class)
        if date_from is not None:
            filters.append(Detection.detected_at_utc >= date_from)
        if date_to is not None:
            filters.append(Detection.detected_at_utc <= date_to)
        if bbox is not None:
            min_lon, min_lat, max_lon, max_lat = bbox
            envelope = ST_MakeEnvelope(min_lon, min_lat, max_lon, max_lat, 4326)
            filters.append(ST_Intersects(Detection.location_geom, envelope))
        if near_lat is not None and near_lon is not None and radius_km is not None:
            target = cast(ST_SetSRID(ST_MakePoint(near_lon, near_lat), 4326), Geography)
            filters.append(
                ST_DWithin(cast(Detection.location_geom, Geography), target, radius_km * 1000.0)
            )

        count_stmt = select(func.count(Detection.id)).where(*filters)
        total = int(db.scalar(count_stmt) or 0)

        items_stmt = (
            select(Detection)
            .where(*filters)
            .order_by(Detection.detected_at_utc.desc(), Detection.confidence_score.desc())
            .limit(limit)
            .offset(offset)
        )
        items = list(db.scalars(items_stmt).all())
        return items, total

    def get_by_id_or_code(self, db: Session, identifier: str) -> Detection | None:
        try:
            uid = UUID(identifier)
            stmt = (
                select(Detection)
                .options(selectinload(Detection.spectral_measurements))
                .where(Detection.id == uid)
            )
        except ValueError:
            stmt = (
                select(Detection)
                .options(selectinload(Detection.spectral_measurements))
                .where(Detection.external_code == identifier)
            )
        return db.scalar(stmt)
