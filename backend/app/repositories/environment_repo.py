from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.metocean import MetoceanObservation


class EnvironmentRepository:
    def list_filtered(
        self,
        db: Session,
        *,
        basin_id: str | None = None,
        source_provider: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[MetoceanObservation], int]:
        filters = []
        if basin_id:
            filters.append(MetoceanObservation.basin_id == basin_id)
        if source_provider:
            filters.append(MetoceanObservation.source_provider == source_provider)
        if date_from is not None:
            filters.append(MetoceanObservation.observed_at_utc >= date_from)
        if date_to is not None:
            filters.append(MetoceanObservation.observed_at_utc <= date_to)

        total = int(db.scalar(select(func.count(MetoceanObservation.id)).where(*filters)) or 0)
        items = list(
            db.scalars(
                select(MetoceanObservation)
                .where(*filters)
                .order_by(MetoceanObservation.observed_at_utc.desc())
                .limit(limit)
                .offset(offset)
            ).all()
        )
        return items, total
