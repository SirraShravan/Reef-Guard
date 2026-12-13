import subprocess
import sys
from pathlib import Path

from geoalchemy2 import Geometry
from sqlalchemy import inspect

from app.models import Base

BACKEND_ROOT = Path(__file__).resolve().parents[1]

EXPECTED_TABLES = {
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


def test_all_required_tables_registered() -> None:
    registered = set(Base.metadata.tables.keys())
    assert EXPECTED_TABLES.issubset(registered), (
        f'Missing tables: {EXPECTED_TABLES - registered}'
    )


def test_spatial_columns_use_srid_4326_and_gist_index() -> None:
    expected_spatial = {
        'basins': [('boundary_geom', 'MULTIPOLYGON')],
        'satellite_scenes': [('footprint_geom', 'POLYGON')],
        'detections': [('location_geom', 'POINT'), ('boundary_geom', 'POLYGON')],
        'metocean_observations': [('location_geom', 'POINT')],
        'drift_runs': [('trajectory_geom', 'LINESTRING')],
        'drift_trajectories': [('position_geom', 'POINT')],
        'coastal_hotspots': [('location_geom', 'POINT'), ('segment_geom', 'LINESTRING')],
    }

    for table_name, cols in expected_spatial.items():
        table = Base.metadata.tables[table_name]
        for col_name, geom_type in cols:
            col = table.c[col_name]
            assert isinstance(col.type, Geometry)
            assert col.type.srid == 4326
            assert col.type.geometry_type == geom_type
            assert col.type.spatial_index is True


def test_foreign_keys_and_constraints_present() -> None:
    detections = Base.metadata.tables['detections']
    fk_targets = {fk.column.table.name for fk in detections.foreign_keys}
    assert fk_targets == {'basins', 'model_versions'}

    check_names = {c.name for c in detections.constraints if c.name}
    assert 'ck_detections_confidence' in check_names
    assert 'ck_detections_class' in check_names

    hotspot_hist = Base.metadata.tables['hotspot_status_history']
    assert {fk.column.table.name for fk in hotspot_hist.foreign_keys} == {'coastal_hotspots'}


def test_seed_script_syntax_and_provenance_flags() -> None:
    seed_path = BACKEND_ROOT / 'scripts' / 'seed.py'
    content = seed_path.read_text(encoding='utf-8')
    assert 'is_synthetic=True' in content
    assert 'is_simulated=True' in content


def test_alembic_offline_sql_generation() -> None:
    result = subprocess.run(
        [sys.executable, '-m', 'alembic', 'upgrade', 'head', '--sql'],
        cwd=str(BACKEND_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f'Alembic offline SQL failed: {result.stderr}'
    sql = result.stdout
    assert 'CREATE EXTENSION IF NOT EXISTS postgis;' in sql
    for table_name in EXPECTED_TABLES:
        assert f'CREATE TABLE {table_name}' in sql
    assert 'gist' in sql.lower()
