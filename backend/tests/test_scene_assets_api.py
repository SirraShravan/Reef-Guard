"""Tests for Milestone 1: Sentinel-2 L2A scene asset inspection and validation."""

from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from geoalchemy2.elements import WKTElement

from app.core.database import SessionLocal, verify_postgis_extension
from app.main import app
from app.models.satellite_scene import SatelliteScene

client = TestClient(app)


def _live_db_available() -> bool:
    try:
        with SessionLocal() as session:
            verify_postgis_extension(session)
        return True
    except Exception:
        return False


requires_live_db = pytest.mark.skipif(
    not _live_db_available(),
    reason='Live PostgreSQL/PostGIS instance not reachable on DATABASE_URL.',
)


@requires_live_db
def test_unknown_scene_returns_404() -> None:
    res = client.get('/api/scenes/S2A_DOES_NOT_EXIST_999/assets')
    assert res.status_code == 404

    res_uuid = client.get(f'/api/scenes/{uuid4()}/assets')
    assert res_uuid.status_code == 404


@requires_live_db
def test_scene_assets_valid_missing_invalid_and_unsupported() -> None:
    test_sid = f'S2B_MSIL2A_TEST_ASSETS_{uuid4().hex[:8].upper()}'
    poly = WKTElement('POLYGON ((82.0 15.0, 83.0 15.0, 83.0 16.0, 82.0 16.0, 82.0 15.0))', srid=4326)

    with SessionLocal() as session:
        scene = SatelliteScene(
            scene_identifier=test_sid,
            sensor='Sentinel-2 MSI',
            platform='Sentinel-2B',
            acquired_at_utc=datetime(2025, 11, 20, 5, 12, tzinfo=timezone.utc),
            cloud_cover_pct=5.2,
            processing_level='L2A',
            footprint_geom=poly,
            metadata_json={
                'provider': 'Copernicus Data Space Ecosystem (STAC v1)',
                'collection': 'sentinel-2-l2a',
                'imagery_downloaded': False,
                'is_synthetic_demo': False,
                'assets': {
                    'B02_10m': {
                        'title': 'Blue (band 2) - 10m',
                        'type': 'image/jp2',
                        'roles': ['data', 'reflectance', 'gsd:10m'],
                        'gsd': 10,
                        'href': 's3://eodata/Sentinel-2/MSI/L2A/B02_10m.jp2',
                    },
                    'B03_10m': {
                        'title': 'Green (band 3) - 10m',
                        'type': 'image/jp2',
                        'roles': ['data', 'gsd:10m'],
                        'href': 'https://catalogue.dataspace.copernicus.eu/B03_10m.jp2',
                    },
                    # B04 intentionally missing
                    'B08_10m': {
                        'title': 'NIR 1 (band 8) - 10m',
                        'type': 'image/jp2',
                        'roles': ['data'],
                        'href': 'https://user:secret_pass@example.com/B08_10m.jp2',
                    },
                    'B11_20m': {
                        'title': 'SWIR 1 (band 11) - 20m',
                        'type': 'text/html',
                        'roles': ['metadata'],
                        'gsd': 20,
                        'href': 'https://example.com/B11_20m.html',
                    },
                    'SCL_20m': {
                        'title': 'Scene classification map - 20m',
                        'type': 'image/jp2',
                        'roles': ['data', 'gsd:20m'],
                        'href': 'ftp://legacy.host/SCL_20m.jp2',
                    },
                    'TCI_10m': {
                        'title': 'True color image',
                        'type': 'image/tiff; application=geotiff; profile=cloud-optimized',
                        'roles': ['visual', 'gsd:10m'],
                        'gsd': 10,
                        'href': 'https://example.com/TCI_10m.tif',
                    },
                },
            },
        )
        session.add(scene)
        session.commit()
        scene_uuid = scene.id

    try:
        res = client.get(f'/api/scenes/{test_sid}/assets')
        assert res.status_code == 200
        body = res.json()
        assert body['scene_identifier'] == test_sid
        assert body['imagery_downloaded'] is False
        assert body['validation_status'] == 'partial'
        assert body['available_count'] == 3  # B02, B03, TCI
        assert body['missing_count'] == 2    # B04, B06
        assert body['invalid_count'] == 2    # B08 (creds), SCL (ftp)
        assert body['unsupported_count'] == 1  # B11 (text/html)

        by_band = {a['band']: a for a in body['assets']}
        assert set(by_band) >= {'B02', 'B03', 'B04', 'B06', 'B08', 'B11', 'SCL'}
        assert by_band['B02']['status'] == 'available'
        assert by_band['B02']['resolution_m'] == 10
        assert by_band['B03']['status'] == 'available'
        assert by_band['B03']['resolution_m'] == 10
        assert by_band['B04']['status'] == 'missing'
        assert by_band['B06']['status'] == 'missing'
        assert by_band['B08']['status'] == 'invalid'
        assert by_band['B08']['url'] is None  # credentials never exposed
        assert by_band['B11']['status'] == 'unsupported'
        assert by_band['SCL']['status'] == 'invalid'
        assert by_band['TCI']['status'] == 'available'

        # Also test lookup by UUID
        res_by_uuid = client.get(f'/api/scenes/{scene_uuid}/assets')
        assert res_by_uuid.status_code == 200
    finally:
        with SessionLocal() as session:
            row = session.get(SatelliteScene, scene_uuid)
            if row is not None:
                session.delete(row)
                session.commit()


@requires_live_db
def test_real_discovered_cdse_scene_assets() -> None:
    list_res = client.get('/api/scenes?basin_id=bay_of_bengal&limit=5')
    assert list_res.status_code == 200
    items = list_res.json()['items']
    real_scenes = [s for s in items if not s['is_synthetic'] and len(s['asset_keys']) > 0]
    if not real_scenes:
        pytest.skip('No real CDSE scenes with assets currently in database.')

    sid = real_scenes[0]['scene_identifier']
    res = client.get(f'/api/scenes/{sid}/assets')
    assert res.status_code == 200
    body = res.json()
    assert body['imagery_downloaded'] is False
    catalog = {a['band'] for a in body['assets']}
    assert {'B02', 'B03', 'B04', 'B06', 'B08', 'B11', 'SCL'}.issubset(catalog)
    b06 = next(a for a in body['assets'] if a['band'] == 'B06')
    b11 = next(a for a in body['assets'] if a['band'] == 'B11')
    if b06['status'] == 'available':
        assert b06['resolution_m'] == 20
    if b11['status'] == 'available':
        assert b11['resolution_m'] == 20
        assert b11['asset_key'] != 'B11_60m'
