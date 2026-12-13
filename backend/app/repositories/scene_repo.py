from datetime import datetime
from typing import Any
from uuid import UUID

from geoalchemy2.elements import WKTElement
from geoalchemy2.functions import ST_Intersects
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.basin import Basin
from app.models.satellite_scene import SatelliteScene


class SceneRepository:
    def get_by_id_or_identifier(self, db: Session, identifier: str) -> SatelliteScene | None:
        try:
            uid = UUID(identifier)
            return db.scalar(select(SatelliteScene).where(SatelliteScene.id == uid))
        except ValueError:
            return db.scalar(
                select(SatelliteScene).where(SatelliteScene.scene_identifier == identifier)
            )
    def list_filtered(
        self,
        db: Session,
        *,
        basin_id: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        max_cloud_cover: float | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[SatelliteScene], int]:
        stmt = select(SatelliteScene)
        count_stmt = select(func.count(SatelliteScene.id))

        if basin_id:
            basin_subq = select(Basin.boundary_geom).where(Basin.id == basin_id).scalar_subquery()
            spatial_cond = ST_Intersects(SatelliteScene.footprint_geom, basin_subq)
            stmt = stmt.where(spatial_cond)
            count_stmt = count_stmt.where(spatial_cond)

        if date_from is not None:
            stmt = stmt.where(SatelliteScene.acquired_at_utc >= date_from)
            count_stmt = count_stmt.where(SatelliteScene.acquired_at_utc >= date_from)

        if date_to is not None:
            stmt = stmt.where(SatelliteScene.acquired_at_utc <= date_to)
            count_stmt = count_stmt.where(SatelliteScene.acquired_at_utc <= date_to)

        if max_cloud_cover is not None:
            cloud_cond = (
                (SatelliteScene.cloud_cover_pct.is_(None))
                | (SatelliteScene.cloud_cover_pct <= max_cloud_cover)
            )
            stmt = stmt.where(cloud_cond)
            count_stmt = count_stmt.where(cloud_cond)

        total = int(db.scalar(count_stmt) or 0)
        items = list(
            db.scalars(
                stmt.order_by(SatelliteScene.acquired_at_utc.desc()).limit(limit).offset(offset)
            ).all()
        )
        return items, total

    def upsert_discovered_scenes(
        self,
        db: Session,
        parsed_records: list[dict[str, Any]],
    ) -> tuple[int, int, list[SatelliteScene]]:
        if not parsed_records:
            return 0, 0, []

        identifiers = [r['scene_identifier'] for r in parsed_records]
        existing_rows = list(
            db.scalars(
                select(SatelliteScene).where(SatelliteScene.scene_identifier.in_(identifiers))
            ).all()
        )
        existing_by_id = {row.scene_identifier: row for row in existing_rows}

        inserted_count = 0
        skipped_count = 0
        result_scenes: list[SatelliteScene] = []

        for rec in parsed_records:
            sid = rec['scene_identifier']
            if sid in existing_by_id:
                skipped_count += 1
                result_scenes.append(existing_by_id[sid])
                continue

            scene = SatelliteScene(
                scene_identifier=sid,
                sensor=rec['sensor'],
                platform=rec['platform'],
                acquired_at_utc=rec['acquired_at_utc'],
                cloud_cover_pct=rec['cloud_cover_pct'],
                processing_level=rec['processing_level'],
                footprint_geom=WKTElement(rec['footprint_wkt'], srid=4326),
                metadata_json=rec['metadata_json'],
            )
            db.add(scene)
            existing_by_id[sid] = scene
            result_scenes.append(scene)
            inserted_count += 1

        if inserted_count > 0:
            db.commit()
            for sc in result_scenes:
                db.refresh(sc)

        return inserted_count, skipped_count, result_scenes
