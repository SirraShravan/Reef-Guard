"""Automated tests for Milestone 2A: CDSE OAuth2 auth & B02 raster download."""

import hashlib
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch
from uuid import uuid4

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from geoalchemy2.elements import WKTElement

from app.core.config import get_settings
from app.core.database import SessionLocal, verify_postgis_extension
from app.main import app
from app.models.satellite_scene import SatelliteScene
from app.services.cdse_auth import CdseAuthService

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


def test_cdse_auth_missing_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('CDSE_USERNAME', '')
    monkeypatch.setenv('CDSE_PASSWORD', '')
    get_settings.cache_clear()
    auth = CdseAuthService()
    with pytest.raises(HTTPException) as exc_info:
        auth.get_access_token()
    assert exc_info.value.status_code == 503
    assert 'CDSE_USERNAME' in str(exc_info.value.detail)
    get_settings.cache_clear()


def test_cdse_auth_password_grant_and_invalid_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv('CDSE_USERNAME', 'user@example.com')
    monkeypatch.setenv('CDSE_PASSWORD', 'super-secret-pw')
    get_settings.cache_clear()
    auth = CdseAuthService()

    ok_resp = MagicMock()
    ok_resp.status_code = 200
    ok_resp.json.return_value = {
        'access_token': 'pw-tok-1',
        'expires_in': 600,
        'refresh_token': 'ref-tok-1',
        'refresh_expires_in': 1800,
    }

    with patch('app.services.cdse_auth.httpx.Client') as mock_client_cls:
        mock_post = mock_client_cls.return_value.__enter__.return_value.post
        mock_post.return_value = ok_resp

        tok = auth.get_access_token()
        assert tok == 'pw-tok-1'
        assert mock_post.call_count == 1
        call_kwargs = mock_post.call_args.kwargs
        assert call_kwargs['data'] == {
            'grant_type': 'password',
            'client_id': 'cdse-public',
            'username': 'user@example.com',
            'password': 'super-secret-pw',
        }

    bad_resp = MagicMock()
    bad_resp.status_code = 401
    auth.clear_cache()

    with patch('app.services.cdse_auth.httpx.Client') as mock_client_cls:
        mock_post = mock_client_cls.return_value.__enter__.return_value.post
        mock_post.return_value = bad_resp

        with pytest.raises(HTTPException) as exc_info:
            auth.get_access_token()
        assert exc_info.value.status_code == 401
        detail = str(exc_info.value.detail)
        assert 'super-secret-pw' not in detail
        assert 'user@example.com' not in detail

    get_settings.cache_clear()


def test_cdse_auth_token_caching_and_expiry(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('CDSE_USERNAME', 'user@example.com')
    monkeypatch.setenv('CDSE_PASSWORD', 'test-password')
    get_settings.cache_clear()
    auth = CdseAuthService()

    mock_resp_1 = MagicMock()
    mock_resp_1.status_code = 200
    mock_resp_1.json.return_value = {
        'access_token': 'tok-1',
        'expires_in': 600,
        'refresh_token': 'ref-1',
        'refresh_expires_in': 1800,
    }

    mock_resp_2 = MagicMock()
    mock_resp_2.status_code = 200
    mock_resp_2.json.return_value = {
        'access_token': 'tok-2',
        'expires_in': 600,
        'refresh_token': 'ref-2',
        'refresh_expires_in': 1800,
    }

    mock_resp_3 = MagicMock()
    mock_resp_3.status_code = 200
    mock_resp_3.json.return_value = {
        'access_token': 'tok-3',
        'expires_in': 600,
    }

    with patch('app.services.cdse_auth.httpx.Client') as mock_client_cls:
        mock_post = mock_client_cls.return_value.__enter__.return_value.post
        mock_post.side_effect = [mock_resp_1, mock_resp_2, mock_resp_3]

        # First call fetches tok-1 via password grant
        assert auth.get_access_token() == 'tok-1'
        assert mock_post.call_count == 1

        # Second call reuses cached tok-1
        assert auth.get_access_token() == 'tok-1'
        assert mock_post.call_count == 1

        # Simulate access token near-expiry while refresh token is valid -> uses refresh_token
        assert auth._cached is not None
        auth._cached.expires_at_monotonic = 0.0
        assert auth.get_access_token() == 'tok-2'
        assert mock_post.call_count == 2
        assert mock_post.call_args_list[1].kwargs['data']['grant_type'] == 'refresh_token'

        # force_refresh=True -> clears cache and re-authenticates via password grant
        assert auth.get_access_token(force_refresh=True) == 'tok-3'
        assert mock_post.call_count == 3
        assert mock_post.call_args_list[2].kwargs['data']['grant_type'] == 'password'

    get_settings.cache_clear()


def _create_test_scene(assets: dict) -> tuple[str, object]:
    sid = f'S2B_MSIL2A_DL_TEST_{uuid4().hex[:8].upper()}'
    poly = WKTElement('POLYGON ((82.0 15.0, 83.0 15.0, 83.0 16.0, 82.0 16.0, 82.0 15.0))', srid=4326)
    with SessionLocal() as session:
        sc = SatelliteScene(
            scene_identifier=sid,
            sensor='Sentinel-2 MSI',
            platform='Sentinel-2B',
            acquired_at_utc=datetime(2025, 11, 30, 5, 0, tzinfo=timezone.utc),
            cloud_cover_pct=2.0,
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


def _delete_test_scene(scene_uuid: object) -> None:
    with SessionLocal() as session:
        row = session.get(SatelliteScene, scene_uuid)
        if row is not None:
            session.delete(row)
            session.commit()


@requires_live_db
def test_unsupported_band_and_invalid_asset_url() -> None:
    sid, suuid = _create_test_scene(
        {
            'B02_10m': {
                'title': 'Blue 10m',
                'type': 'image/jp2',
                'gsd': 10,
                'href': 'ftp://unsafe.host/B02_10m.jp2',
            },
            'B99_10m': {
                'title': 'Unsupported Band',
                'type': 'image/jp2',
                'gsd': 10,
                'href': 'https://zipper.dataspace.copernicus.eu/odata/v1/B99.jp2',
            },
        }
    )
    try:
        bad_band = client.post(f'/api/scenes/{sid}/assets/B99_10m/download')
        assert bad_band.status_code == 400

        bad_url = client.post(f'/api/scenes/{sid}/assets/B02_10m/download')
        assert bad_url.status_code == 422
    finally:
        _delete_test_scene(suuid)


@requires_live_db
def test_interrupted_and_invalid_jp2_download_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv('SATELLITE_STORAGE_DIR', str(tmp_path))
    get_settings.cache_clear()

    sid, suuid = _create_test_scene(
        {
            'B02_10m': {
                'title': 'Blue 10m',
                'type': 'image/jp2',
                'gsd': 10,
                'href': 's3://eodata/B02_10m.jp2',
                'alternate_https_href': 'https://zipper.dataspace.copernicus.eu/odata/v1/Products(1)/$value',
            }
        }
    )

    @contextmanager
    def _truncated_stream(*_args, **_kwargs):
        resp = MagicMock()
        resp.status_code = 200
        resp.headers = {'Content-Length': '500'}
        resp.iter_bytes.return_value = [b'\x00\x00\x00\x0cjP  \r\n\x87\n' + b'abc']
        yield resp

    try:
        with (
            patch('app.services.raster_downloader.cdse_auth_service.get_access_token', return_value='mock-tok'),
            patch('app.services.raster_downloader.httpx.Client') as mock_dl_client,
        ):
            mock_dl_client.return_value.__enter__.return_value.stream = _truncated_stream
            res = client.post(f'/api/scenes/{sid}/assets/B02_10m/download')
            assert res.status_code == 502

        assert not (tmp_path / sid / 'B02.jp2').exists()
        assert not (tmp_path / sid / 'B02.jp2.tmp').exists()

        assets_res = client.get(f'/api/scenes/{sid}/assets')
        assert assets_res.status_code == 200
        assert assets_res.json()['imagery_downloaded'] is False
        b02 = next(a for a in assets_res.json()['assets'] if a['band'] == 'B02')
        assert b02['download_status'] == 'failed'
    finally:
        _delete_test_scene(suuid)
        get_settings.cache_clear()


@requires_live_db
def test_successful_b02_download_checksum_and_jp2_validation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv('SATELLITE_STORAGE_DIR', str(tmp_path))
    get_settings.cache_clear()

    sid, suuid = _create_test_scene(
        {
            'B02_10m': {
                'title': 'Blue 10m',
                'type': 'image/jp2',
                'gsd': 10,
                'href': 's3://eodata/B02_10m.jp2',
                'alternate_https_href': 'https://zipper.dataspace.copernicus.eu/odata/v1/Products(1)/$value',
            }
        }
    )
    expected_sha = hashlib.sha256(VALID_JP2_BYTES).hexdigest()

    @contextmanager
    def _valid_stream(*_args, **_kwargs):
        resp = MagicMock()
        resp.status_code = 200
        resp.headers = {'Content-Length': str(len(VALID_JP2_BYTES))}
        resp.iter_bytes.return_value = [VALID_JP2_BYTES[:24], VALID_JP2_BYTES[24:]]
        yield resp

    try:
        with (
            patch('app.services.raster_downloader.cdse_auth_service.get_access_token', return_value='mock-tok'),
            patch('app.services.raster_downloader.httpx.Client') as mock_dl_client,
        ):
            mock_dl_client.return_value.__enter__.return_value.stream = _valid_stream
            res = client.post(f'/api/scenes/{sid}/assets/B02_10m/download')
            assert res.status_code == 200
            body = res.json()
            assert body['status'] == 'completed'
            assert body['band'] == 'B02'
            assert body['sha256'] == expected_sha
            assert body['file_size_bytes'] == len(VALID_JP2_BYTES)
            assert body['imagery_downloaded'] is True
            assert 'file_path' not in body  # Never expose local server filesystem path

        stored_file = tmp_path / sid / 'B02.jp2'
        assert stored_file.exists()
        assert stored_file.read_bytes() == VALID_JP2_BYTES

        assets_res = client.get(f'/api/scenes/{sid}/assets')
        assert assets_res.status_code == 200
        assert assets_res.json()['imagery_downloaded'] is True
        b02 = next(a for a in assets_res.json()['assets'] if a['band'] == 'B02')
        assert b02['download_status'] == 'completed'
        assert b02['sha256'] == expected_sha
    finally:
        _delete_test_scene(suuid)
        get_settings.cache_clear()


@requires_live_db
def test_rejected_download_token_retries_once_then_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv('SATELLITE_STORAGE_DIR', str(tmp_path))
    get_settings.cache_clear()

    sid, suuid = _create_test_scene(
        {
            'B02_10m': {
                'title': 'Blue 10m',
                'type': 'image/jp2',
                'gsd': 10,
                'href': 's3://eodata/B02_10m.jp2',
                'alternate_https_href': 'https://zipper.dataspace.copernicus.eu/odata/v1/Products(1)/$value',
            }
        }
    )

    @contextmanager
    def _unauthorized_stream(*_args, **_kwargs):
        resp = MagicMock()
        resp.status_code = 401
        resp.headers = {}
        yield resp

    try:
        with (
            patch(
                'app.services.raster_downloader.cdse_auth_service.get_access_token',
                side_effect=['stale-tok', 'fresh-tok'],
            ) as mock_get_token,
            patch('app.services.raster_downloader.httpx.Client') as mock_dl_client,
        ):
            mock_dl_client.return_value.__enter__.return_value.stream = _unauthorized_stream
            res = client.post(f'/api/scenes/{sid}/assets/B02_10m/download')
            assert res.status_code == 401
            assert 'rejected the access token' in res.json()['detail']
            assert mock_get_token.call_count == 2
            assert mock_get_token.call_args_list[1].kwargs == {'force_refresh': True}

        assets_res = client.get(f'/api/scenes/{sid}/assets')
        b02 = next(a for a in assets_res.json()['assets'] if a['band'] == 'B02')
        assert b02['download_status'] == 'failed'
    finally:
        _delete_test_scene(suuid)
        get_settings.cache_clear()


@requires_live_db
def test_redirect_handling_does_not_leak_bearer_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv('SATELLITE_STORAGE_DIR', str(tmp_path))
    get_settings.cache_clear()

    sid, suuid = _create_test_scene(
        {
            'B02_10m': {
                'title': 'Blue 10m',
                'type': 'image/jp2',
                'gsd': 10,
                'href': 's3://eodata/B02_10m.jp2',
                'alternate_https_href': 'https://zipper.dataspace.copernicus.eu/odata/v1/Products(1)/$value',
            }
        }
    )

    recorded_hops: list[tuple[str, dict[str, str]]] = []

    @contextmanager
    def _redirect_stream(_method: str, url: str, headers: dict[str, str] | None = None, **_kwargs):
        recorded_hops.append((url, dict(headers or {})))
        resp = MagicMock()
        if url.startswith('https://zipper.dataspace.copernicus.eu/'):
            resp.status_code = 302
            resp.headers = {'Location': 'https://download.dataspace.copernicus.eu/odata/v1/step2'}
        elif url.startswith('https://download.dataspace.copernicus.eu/'):
            resp.status_code = 302
            resp.headers = {'Location': 'https://object-storage.example.net/presigned/B02.jp2'}
        else:
            resp.status_code = 200
            resp.headers = {'Content-Length': str(len(VALID_JP2_BYTES))}
            resp.iter_bytes.return_value = [VALID_JP2_BYTES]
        yield resp

    try:
        with (
            patch(
                'app.services.raster_downloader.cdse_auth_service.get_access_token',
                return_value='secret-bearer-tok',
            ),
            patch('app.services.raster_downloader.httpx.Client') as mock_dl_client,
        ):
            mock_dl_client.return_value.__enter__.return_value.stream = _redirect_stream
            res = client.post(f'/api/scenes/{sid}/assets/B02_10m/download')
            assert res.status_code == 200

        assert len(recorded_hops) == 3
        assert recorded_hops[0][1].get('Authorization') == 'Bearer secret-bearer-tok'
        assert recorded_hops[1][1].get('Authorization') == 'Bearer secret-bearer-tok'
        assert 'Authorization' not in recorded_hops[2][1]
    finally:
        _delete_test_scene(suuid)
        get_settings.cache_clear()
