"""Live PostgreSQL + PostGIS spatial integration tests.

These tests require a running PostgreSQL 16 + PostGIS 3.4 instance
(see `docker-compose.yml` and `docs/LOCAL_DATABASE_SETUP.md`).
They are automatically skipped when no live database is reachable.
"""

import pytest
from geoalchemy2.functions import (
    ST_DWithin,
    ST_Intersects,
    ST_MakeEnvelope,
    ST_SetSRID,
    ST_MakePoint,
    ST_SRID,
    ST_Within,
)
from sqlalchemy import cast, func, select, text
from geoalchemy2 import Geography

from app.core.database import SessionLocal, verify_postgis_extension
from app.models import Basin, CoastalHotspot, Detection
from scripts.seed import seed_database


def _live_db_available() -> bool:
    try:
        with SessionLocal() as session:
            verify_postgis_extension(session)
        return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(
    not _live_db_available(),
    reason='Live PostgreSQL/PostGIS instance not reachable on DATABASE_URL.',
)


def test_live_postgis_tables_and_gist_indexes() -> None:
    with SessionLocal() as session:
        tables = set(
            session.execute(
                text(
                    "SELECT tablename FROM pg_tables WHERE schemaname = 'public';"
                )
            ).scalars()
        )
        expected = {
            'basins',
            'satellite_scenes',
            'model_versions',
            'detections',
            'detection_sources',
            'spectral_measurements',
            'metocean_observations',
            'drift_runs',
            'drift_trajectories',
            'coastal_hotspots',
            'hotspot_status_history',
            'knowledge_documents',
            'document_chunks',
        }
        assert expected.issubset(tables)

        gist_indexes = session.execute(
            text(
                "SELECT indexname FROM pg_indexes "
                "WHERE schemaname = 'public' AND indexdef ILIKE '%USING gist%';"
            )
        ).scalars().all()
        assert len(gist_indexes) >= 8


def test_idempotent_seed_execution() -> None:
    with SessionLocal() as session:
        seed_database(session)
        second_run = seed_database(session)
        assert second_run == {
            'basins': 0,
            'detections': 0,
            'metocean': 0,
            'drift_runs': 0,
            'hotspots': 0,
        }


def test_detections_within_bounding_box() -> None:
    with SessionLocal() as session:
        bbox = ST_MakeEnvelope(80.0, 13.0, 86.0, 19.0, 4326)
        results = session.scalars(
            select(Detection).where(ST_Intersects(Detection.location_geom, bbox))
        ).all()
        codes = {d.external_code for d in results}
        assert 'DET-2026-0842' in codes


def test_detections_near_coordinate() -> None:
    with SessionLocal() as session:
        target = cast(ST_SetSRID(ST_MakePoint(82.65, 16.42), 4326), Geography)
        results = session.scalars(
            select(Detection).where(
                ST_DWithin(cast(Detection.location_geom, Geography), target, 25000)
            )
        ).all()
        assert any(d.external_code == 'DET-2026-0842' for d in results)


def test_hotspots_within_basin_and_srid_4326() -> None:
    with SessionLocal() as session:
        rows = session.execute(
            select(
                CoastalHotspot.sector_code,
                ST_SRID(CoastalHotspot.location_geom),
            )
            .join(Basin, CoastalHotspot.basin_id == Basin.id)
            .where(
                Basin.id == 'bay_of_bengal',
                ST_Within(CoastalHotspot.location_geom, Basin.boundary_geom),
            )
        ).all()
        assert len(rows) >= 1
        for _code, srid in rows:
            assert srid == 4326
