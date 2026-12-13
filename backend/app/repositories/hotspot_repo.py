from datetime import datetime, timezone
from uuid import UUID

from geoalchemy2.functions import ST_Intersects, ST_MakeEnvelope
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.hotspot import CoastalHotspot, HotspotStatusHistory


class HotspotRepository:
    def list_filtered(
        self,
        db: Session,
        *,
        basin_id: str | None = None,
        risk_category: str | None = None,
        verification_status: str | None = None,
        bbox: tuple[float, float, float, float] | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[CoastalHotspot], int]:
        filters = []
        if basin_id:
            filters.append(CoastalHotspot.basin_id == basin_id)
        if risk_category:
            filters.append(CoastalHotspot.risk_category == risk_category)
        if verification_status:
            filters.append(CoastalHotspot.verification_status == verification_status)
        if bbox is not None:
            min_lon, min_lat, max_lon, max_lat = bbox
            envelope = ST_MakeEnvelope(min_lon, min_lat, max_lon, max_lat, 4326)
            filters.append(ST_Intersects(CoastalHotspot.location_geom, envelope))

        total = int(db.scalar(select(func.count(CoastalHotspot.id)).where(*filters)) or 0)
        items = list(
            db.scalars(
                select(CoastalHotspot)
                .where(*filters)
                .order_by(CoastalHotspot.priority_score.desc())
                .limit(limit)
                .offset(offset)
            ).all()
        )
        return items, total

    def get_by_id_or_code(self, db: Session, identifier: str) -> CoastalHotspot | None:
        try:
            uid = UUID(identifier)
            return db.scalar(select(CoastalHotspot).where(CoastalHotspot.id == uid))
        except ValueError:
            return db.scalar(select(CoastalHotspot).where(CoastalHotspot.sector_code == identifier))

    def update_verification_status(
        self,
        db: Session,
        hotspot: CoastalHotspot,
        *,
        new_status: str,
        changed_by: str,
        reason: str | None = None,
    ) -> CoastalHotspot:
        previous_status = hotspot.verification_status
        now = datetime.now(timezone.utc)
        hotspot.verification_status = new_status
        hotspot.updated_at = now

        history_entry = HotspotStatusHistory(
            hotspot_id=hotspot.id,
            previous_status=previous_status,
            new_status=new_status,
            changed_by=changed_by,
            notes=reason,
            changed_at_utc=now,
        )
        db.add(history_entry)
        db.commit()
        db.refresh(hotspot)
        return hotspot
