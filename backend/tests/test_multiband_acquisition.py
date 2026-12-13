"""Tests for Milestone 3.2: Multi-band Sentinel-2 asset acquisition (B02, B03, B04, B08)."""

import hashlib
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch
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
from app.services.raster_downloader import _active_downloads, _in_flight_lock

client = TestClient(app)
VALID_JP2_BYTES = b'\x00\x00\x00\x0cjP  \r\n\x87\n' + b'\x00' * 64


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


def _create_multiband_scene(assets: dict) -> tuple[str, object]:
    sid = f'S2C_MSIL2A_MB_TEST_{uuid4().hex[:8].upper()}'
    poly = WKTElement('POLYGON ((82.0 15.0, 83.0 15.0, 83.0 16.0, 82.0 16.0, 82.0 15.0))', srid=4326)
    with SessionLocal() as session:
        sc = SatelliteScene(
            scene_identifier=sid,
            sensor='Sentinel-2 MSI',
            platform='Sentinel-2C',
            acquired_at_utc=datetime(2026, 12, 13, 5, 12, tzinfo=timezone.utc),
            cloud_cover_pct=4.0,
            processing_level='L2A',
            footprint_geom=poly,
            metadata_json={
                'provider': 'Copernicus Data Space Ecosystem (STAC v1)',
                'collection': 'sentinel-2-l2a',
                'imagery_downloaded': False,
                'is_synthetic_demo': False,
                'assets': assets,
            },
        )
        session.add(sc)
        session.commit()
        return sid, sc.id


def _delete_scene(suuid: object) -> None:
    with SessionLocal() as session:
        row = session.get(SatelliteScene, suuid)
        if row is not None:
            session.delete(row)
            session.commit()


def _stac_assets() -> dict:
    return {
        key: {
            'title': f'{key} reflectance',
            'type': 'image/jp2',
            'gsd': 10,
            'href': f's3://eodata/{key}.jp2',
            'alternate_https_href': f'https://zipper.dataspace.copernicus.eu/odata/v1/{key}/$value',
        }
        for key in ('B02_10m', 'B03_10m', 'B04_10m', 'B08_10m')
    }


@requires_live_db
def test_multiband_download_all_four_bands_and_duplicate_protection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv('SATELLITE_STORAGE_DIR', str(tmp_path))
    get_settings.cache_clear()
    sid, suuid = _create_multiband_scene(_stac_assets())

    requested_urls: list[str] = []

    @contextmanager
    def _band_stream(_method: str, url: str, **_kwargs):
        requested_urls.append(url)
        resp = MagicMock()
        resp.status_code = 200
        resp.headers = {'Content-Length': str(len(VALID_JP2_BYTES))}
        resp.iter_bytes.return_value = [VALID_JP2_BYTES]
        yield resp

    try:
        with (
            patch('app.services.raster_downloader.cdse_auth_service.get_access_token', return_value='mock-tok'),
            patch('app.services.raster_downloader.httpx.Client') as mock_dl_client,
        ):
            mock_dl_client.return_value.__enter__.return_value.stream = _band_stream
            for band, key in [('B02', 'B02_10m'), ('B03', 'B03_10m'), ('B04', 'B04_10m'), ('B08', 'B08_10m')]:
                res = client.post(f'/api/scenes/{sid}/assets/{key}/download')
                assert res.status_code == 200
                body = res.json()
                assert body['band'] == band
                assert body['asset_key'] == key
                assert body['status'] == 'completed'
                assert body['sha256'] == hashlib.sha256(VALID_JP2_BYTES).hexdigest()
                assert (tmp_path / sid / f'{band}.jp2').exists()

            # Duplicate download protection when already completed on disk
            dup_res = client.post(f'/api/scenes/{sid}/assets/B03_10m/download')
            assert dup_res.status_code == 409

        assert requested_urls == [
            'https://zipper.dataspace.copernicus.eu/odata/v1/B02_10m/$value',
            'https://zipper.dataspace.copernicus.eu/odata/v1/B03_10m/$value',
            'https://zipper.dataspace.copernicus.eu/odata/v1/B04_10m/$value',
            'https://zipper.dataspace.copernicus.eu/odata/v1/B08_10m/$value',
        ]
    finally:
        _delete_scene(suuid)
        get_settings.cache_clear()


@requires_live_db
def test_concurrent_duplicate_download_blocked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv('SATELLITE_STORAGE_DIR', str(tmp_path))
    get_settings.cache_clear()
    sid, suuid = _create_multiband_scene(_stac_assets())

    try:
        with _in_flight_lock:
            _active_downloads.add((str(suuid), 'B04'))
        res = client.post(f'/api/scenes/{sid}/assets/B04_10m/download')
        assert res.status_code == 409
        assert 'already in progress' in res.json()['detail']
    finally:
        with _in_flight_lock:
            _active_downloads.discard((str(suuid), 'B04'))
        _delete_scene(suuid)
        get_settings.cache_clear()


@requires_live_db
def test_missing_asset_invalid_url_and_jp2_failure_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv('SATELLITE_STORAGE_DIR', str(tmp_path))
    get_settings.cache_clear()
    sid, suuid = _create_multiband_scene(
        {
            'B02_10m': {
                'title': 'Blue 10m',
                'type': 'image/jp2',
                'gsd': 10,
                'href': 'ftp://unsafe.host/B02.jp2',
            },
            'B08_10m': {
                'title': 'NIR 10m',
                'type': 'image/jp2',
                'gsd': 10,
                'href': 'https://zipper.dataspace.copernicus.eu/odata/v1/B08_10m/$value',
            },
        }
    )

    @contextmanager
    def _bad_jp2_stream(*_args, **_kwargs):
        resp = MagicMock()
        resp.status_code = 200
        resp.headers = {'Content-Length': '16'}
        resp.iter_bytes.return_value = [b'NOT_A_JP2_HEADER']
        yield resp

    try:
        # Missing B03 asset in STAC metadata
        missing_res = client.post(f'/api/scenes/{sid}/assets/B03_10m/download')
        assert missing_res.status_code == 404

        # Invalid URL scheme on B02
        bad_url_res = client.post(f'/api/scenes/{sid}/assets/B02_10m/download')
        assert bad_url_res.status_code == 422

        # Invalid JP2 payload on B08 cleans up temp file and marks failed
        with (
            patch('app.services.raster_downloader.cdse_auth_service.get_access_token', return_value='mock-tok'),
            patch('app.services.raster_downloader.httpx.Client') as mock_dl_client,
        ):
            mock_dl_client.return_value.__enter__.return_value.stream = _bad_jp2_stream
            bad_jp2 = client.post(f'/api/scenes/{sid}/assets/B08_10m/download')
            assert bad_jp2.status_code == 502

        assert not (tmp_path / sid / 'B08.jp2').exists()
        assert not (tmp_path / sid / 'B08.jp2.tmp').exists()
    finally:
        _delete_scene(suuid)
        get_settings.cache_clear()


@requires_live_db
def test_inspect_all_four_downloaded_bands(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv('SATELLITE_STORAGE_DIR', str(tmp_path))
    get_settings.cache_clear()

    sid = f'S2C_MSIL2A_INSP4_{uuid4().hex[:8].upper()}'
    scene_dir = tmp_path / sid
    scene_dir.mkdir(parents=True, exist_ok=True)
    downloads: dict = {}

    for idx, (band, key) in enumerate(
        [('B02', 'B02_10m'), ('B03', 'B03_10m'), ('B04', 'B04_10m'), ('B08', 'B08_10m')],
        start=1,
    ):
        tif_path = scene_dir / f'{band}.tif'
        arr = np.full((2, 2), idx * 100, dtype=np.uint16)
        with rasterio.open(
            tif_path,
            'w',
            driver='GTiff',
            height=2,
            width=2,
            count=1,
            dtype='uint16',
            crs='EPSG:32644',
            transform=from_origin(600000.0, 1800000.0, 10.0, 10.0),
            nodata=0,
        ) as dst:
            dst.write(arr, 1)
        downloads[band] = {
            'band': band,
            'asset_key': key,
            'status': 'completed',
            'file_path': f'{sid}/{band}.tif',
        }

    poly = WKTElement('POLYGON ((82.0 15.0, 83.0 15.0, 83.0 16.0, 82.0 16.0, 82.0 15.0))', srid=4326)
    with SessionLocal() as session:
        sc = SatelliteScene(
            scene_identifier=sid,
            sensor='Sentinel-2 MSI',
            platform='Sentinel-2C',
            acquired_at_utc=datetime(2026, 12, 13, 5, 12, tzinfo=timezone.utc),
            cloud_cover_pct=2.0,
            processing_level='L2A',
            footprint_geom=poly,
            metadata_json={
                'provider': 'Copernicus Data Space Ecosystem (STAC v1)',
                'collection': 'sentinel-2-l2a',
                'imagery_downloaded': True,
                'is_synthetic_demo': True,
                'downloads': downloads,
            },
        )
        session.add(sc)
        session.commit()
        suuid = sc.id

    try:
        for idx, (band, key) in enumerate(
            [('B02', 'B02_10m'), ('B03', 'B03_10m'), ('B04', 'B04_10m'), ('B08', 'B08_10m')],
            start=1,
        ):
            res = client.get(f'/api/scenes/{sid}/assets/{key}/inspect')
            assert res.status_code == 200
            body = res.json()
            assert body['band'] == band
            assert body['asset_key'] == key
            assert body['validation_status'] == 'valid'
            assert body['statistics']['mean'] == pytest.approx(idx * 100.0)
    finally:
        _delete_scene(suuid)
        get_settings.cache_clear()
