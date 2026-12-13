"""Unit and API tests for Milestone 3.1: Sentinel-2 raster inspection and metadata extraction."""

from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import numpy as np
import pytest
import rasterio
from fastapi.testclient import TestClient
from geoalchemy2.elements import WKTElement
from rasterio.transform import from_origin

from app.core.config import get_settings
from app.core.database import SessionLocal, verify_postgis_extension
from app.main import app
from app.models.satellite_scene import SatelliteScene
from app.services.raster_inspection import RasterInspectionError, inspect_raster_file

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


def _write_synthetic_geotiff(
    path: Path,
    data: np.ndarray,
    *,
    crs: str | None = 'EPSG:32644',
    nodata: int | float | None = 0,
    compress: str | None = 'LZW',
) -> None:
    profile: dict = {
        'driver': 'GTiff',
        'height': data.shape[0],
        'width': data.shape[1],
        'count': 1,
        'dtype': data.dtype,
        'transform': from_origin(600000.0, 1800000.0, 10.0, 10.0),
    }
    if crs is not None:
        profile['crs'] = crs
    if nodata is not None:
        profile['nodata'] = nodata
    if compress is not None:
        profile['compress'] = compress

    with rasterio.open(path, 'w', **profile) as dst:
        dst.write(data, 1)


def test_inspect_valid_synthetic_geotiff(tmp_path: Path) -> None:
    tif_path = tmp_path / 'B02_valid.tif'
    arr = np.array(
        [
            [0, 100, 200, 300],
            [400, 500, 0, 600],
            [700, 800, 900, 0],
        ],
        dtype=np.uint16,
    )
    _write_synthetic_geotiff(tif_path, arr, crs='EPSG:32644', nodata=0, compress='LZW')

    meta = inspect_raster_file(tif_path)
    assert meta.driver == 'GTiff'
    assert meta.width == 4
    assert meta.height == 3
    assert meta.band_count == 1
    assert meta.crs == 'EPSG:32644'
    assert meta.transform == [10.0, 0.0, 600000.0, 0.0, -10.0, 1800000.0]
    assert meta.pixel_resolution.x == pytest.approx(10.0)
    assert meta.pixel_resolution.y == pytest.approx(10.0)
    assert meta.bounds.left == pytest.approx(600000.0)
    assert meta.bounds.top == pytest.approx(1800000.0)
    assert meta.bounds.right == pytest.approx(600040.0)
    assert meta.bounds.bottom == pytest.approx(1799970.0)
    assert meta.dtype == 'uint16'
    assert meta.nodata == 0
    assert meta.compression == 'LZW'
    assert meta.statistics.valid_pixel_count == 9
    assert meta.statistics.total_pixel_count == 12
    assert meta.statistics.valid_pixel_pct == pytest.approx(75.0)
    assert meta.statistics.min == pytest.approx(100.0)
    assert meta.statistics.max == pytest.approx(900.0)
    assert meta.statistics.mean == pytest.approx(500.0)


def test_inspect_missing_file_raises_404(tmp_path: Path) -> None:
    with pytest.raises(RasterInspectionError) as exc_info:
        inspect_raster_file(tmp_path / 'does_not_exist.jp2')
    assert exc_info.value.status_code == 404


def test_inspect_corrupted_file_raises_422(tmp_path: Path) -> None:
    bad_file = tmp_path / 'corrupted.jp2'
    bad_file.write_bytes(b'not-a-valid-raster-at-all')
    with pytest.raises(RasterInspectionError) as exc_info:
        inspect_raster_file(bad_file)
    assert exc_info.value.status_code == 422


def test_inspect_missing_crs_raises_422(tmp_path: Path) -> None:
    tif_path = tmp_path / 'no_crs.tif'
    arr = np.ones((4, 4), dtype=np.uint16) * 250
    _write_synthetic_geotiff(tif_path, arr, crs=None, nodata=0, compress=None)
    with pytest.raises(RasterInspectionError) as exc_info:
        inspect_raster_file(tif_path)
    assert exc_info.value.status_code == 422
    assert 'CRS' in exc_info.value.message


def test_inspect_all_nodata_raises_422(tmp_path: Path) -> None:
    tif_path = tmp_path / 'all_nodata.tif'
    arr = np.zeros((4, 4), dtype=np.uint16)
    _write_synthetic_geotiff(tif_path, arr, crs='EPSG:32644', nodata=0, compress=None)
    with pytest.raises(RasterInspectionError) as exc_info:
        inspect_raster_file(tif_path)
    assert exc_info.value.status_code == 422
    assert 'NoData' in exc_info.value.message


@requires_live_db
def test_inspect_scene_asset_api_endpoint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv('SATELLITE_STORAGE_DIR', str(tmp_path))
    get_settings.cache_clear()

    sid = f'S2C_MSIL2A_INSP_TEST_{uuid4().hex[:8].upper()}'
    scene_dir = tmp_path / sid
    scene_dir.mkdir(parents=True, exist_ok=True)
    tif_path = scene_dir / 'B02.tif'
    arr = np.array([[0, 200], [400, 600]], dtype=np.uint16)
    _write_synthetic_geotiff(tif_path, arr, crs='EPSG:32644', nodata=0, compress='LZW')

    poly = WKTElement('POLYGON ((82.0 15.0, 83.0 15.0, 83.0 16.0, 82.0 16.0, 82.0 15.0))', srid=4326)
    with SessionLocal() as session:
        sc = SatelliteScene(
            scene_identifier=sid,
            sensor='Sentinel-2 MSI',
            platform='Sentinel-2C',
            acquired_at_utc=datetime(2026, 12, 13, 5, 12, tzinfo=timezone.utc),
            cloud_cover_pct=3.5,
            processing_level='L2A',
            footprint_geom=poly,
            metadata_json={
                'provider': 'Copernicus Data Space Ecosystem (STAC v1)',
                'collection': 'sentinel-2-l2a',
                'imagery_downloaded': True,
                'is_synthetic_demo': True,
                'downloads': {
                    'B02': {
                        'band': 'B02',
                        'asset_key': 'B02_10m',
                        'status': 'completed',
                        'file_path': f'{sid}/B02.tif',
                    }
                },
            },
        )
        session.add(sc)
        session.commit()
        suuid = sc.id

    try:
        ok_res = client.get(f'/api/scenes/{sid}/assets/B02_10m/inspect')
        assert ok_res.status_code == 200
        body = ok_res.json()
        assert body['scene_identifier'] == sid
        assert body['band'] == 'B02'
        assert body['asset_key'] == 'B02_10m'
        assert body['validation_status'] == 'valid'
        assert body['width'] == 2
        assert body['height'] == 2
        assert body['band_count'] == 1
        assert body['crs'] == 'EPSG:32644'
        assert body['statistics']['valid_pixel_pct'] == pytest.approx(75.0)
        assert body['statistics']['mean'] == pytest.approx(400.0)
        assert 'file_path' not in body

        not_dl = client.get(f'/api/scenes/{sid}/assets/B04_10m/inspect')
        assert not_dl.status_code == 404

        bad_band = client.get(f'/api/scenes/{sid}/assets/INVALID_BAND/inspect')
        assert bad_band.status_code == 400

        unknown_scene = client.get('/api/scenes/UNKNOWN_SCENE_ID/assets/B02_10m/inspect')
        assert unknown_scene.status_code == 404
    finally:
        with SessionLocal() as session:
            row = session.get(SatelliteScene, suuid)
            if row is not None:
                session.delete(row)
                session.commit()
        get_settings.cache_clear()
