from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.basin import Basin


class BasinRepository:
    def list_all(self, db: Session) -> list[Basin]:
        stmt = select(Basin).order_by(Basin.name.asc())
        return list(db.scalars(stmt).all())

    def get_by_id(self, db: Session, basin_id: str) -> Basin | None:
        return db.get(Basin, basin_id)
