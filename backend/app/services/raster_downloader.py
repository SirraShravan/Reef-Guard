"""Controlled multi-band Sentinel-2 L2A raster downloader (B02, B03, B04, B06, B08, B11, SCL)."""

import hashlib
import os
import re
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import urljoin, urlparse

import httpx
from fastapi import HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.core.config import get_settings
from app.models.satellite_scene import SatelliteScene
from app.repositories.scene_repo import SceneRepository
from app.schemas.scene import AssetDownloadResponse
from app.services.cdse_auth import cdse_auth_service
from app.services.satellite_ingestion import (
    DOWNLOADABLE_BAND_KEYS,
    TARGET_SENTINEL2_BANDS,
    asset_matches_expected_gsd,
    select_stac_asset_for_band,
    _validate_asset,
)

CDSE_DOWNLOAD_PROVIDER = 'Copernicus Data Space Ecosystem (OData / OIDC)'
ALLOWED_B02_KEYS = ('B02_10m', 'B02')
SUPPORTED_BAND_KEYS: dict[str, tuple[str, ...]] = {
    band: aliases
    for band, aliases in TARGET_SENTINEL2_BANDS
    if band in DOWNLOADABLE_BAND_KEYS
}

_in_flight_lock = threading.Lock()
_active_downloads: set[tuple[str, str]] = set()

# ISO/IEC 15444-1 JP2 Signature Box (12 bytes) and raw codestream SOC+SIZ (4 bytes)
_JP2_SIGNATURE_BOX = b'\x00\x00\x00\x0cjP  \r\n\x87\n'
_J2K_CODESTREAM_MAGIC = b'\xff\x4f\xff\x51'
_SAFE_ID_RE = re.compile(r'[^A-Za-z0-9._-]+')

_scene_repo = SceneRepository()


def _sanitize_segment(value: str) -> str:
    cleaned = _SAFE_ID_RE.sub('_', value).strip('._')
    if not cleaned:
        raise ValueError('Invalid scene identifier for storage path.')
    return cleaned


def _get_storage_root() -> Path:
    settings = get_settings()
    raw = Path(settings.satellite_storage_dir)
    if raw.is_absolute():
        return raw
    backend_root = Path(__file__).resolve().parents[2]
    return backend_root / raw


def _is_trusted_cdse_host(hostname: str | None) -> bool:
    if not hostname:
        return False
    normalized = hostname.strip().lower().rstrip('.')
    return normalized == 'dataspace.copernicus.eu' or normalized.endswith('.dataspace.copernicus.eu')


def validate_https_download_url(url: str) -> str:
    parsed = urlparse(url.strip())
    if parsed.scheme not in {'https', 'http'} or not parsed.netloc or not parsed.path:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Resolved download URL has unsupported scheme '{parsed.scheme or 'none'}'.",
        )
    lower = url.lower()
    if parsed.username or parsed.password or any(
        hint in lower for hint in ('access_token=', 'client_secret=', 'password=')
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail='Resolved download URL rejected because it contains embedded credentials.',
        )
    return url.strip()


def validate_jp2_file(file_path: Path, expected_size: int | None = None) -> int:
    if not file_path.exists() or not file_path.is_file():
        raise ValueError('Downloaded raster file does not exist.')

    actual_size = file_path.stat().st_size
    if actual_size <= 0:
        raise ValueError('Downloaded raster file is empty (0 bytes).')

    if expected_size is not None and actual_size != expected_size:
        raise ValueError(
            f'Incomplete download: expected {expected_size} bytes, received {actual_size} bytes.'
        )

    with file_path.open('rb') as f:
        header = f.read(12)

    if not (
        header.startswith(_JP2_SIGNATURE_BOX) or header.startswith(_J2K_CODESTREAM_MAGIC)
    ):
        raise ValueError(
            'Downloaded file failed JPEG 2000 (JP2) magic-header validation.'
        )

    return actual_size


def _persist_download_record(
    db: Session,
    scene: SatelliteScene,
    band: str,
    record: dict[str, Any],
) -> None:
    meta = dict(scene.metadata_json or {})
    downloads = dict(meta.get('downloads') or {})
    downloads[band] = record
    meta['downloads'] = downloads
    meta['imagery_downloaded'] = any(
        isinstance(entry, dict) and entry.get('status') == 'completed'
        for entry in downloads.values()
    )
    scene.metadata_json = meta
    flag_modified(scene, 'metadata_json')
    db.commit()
    db.refresh(scene)


def resolve_asset_download_url(
    scene: SatelliteScene,
    matched_key: str,
    asset_meta: dict[str, Any],
) -> str:
    alt_https = asset_meta.get('alternate_https_href')
    if isinstance(alt_https, str) and alt_https.strip():
        return validate_https_download_url(alt_https)

    href = asset_meta.get('href')
    if isinstance(href, str) and href.strip().lower().startswith(('https://', 'http://')):
        return validate_https_download_url(href)

    # If href is s3://..., resolve the official OData HTTPS URL via CDSE STAC item endpoint
    if isinstance(href, str) and href.strip().lower().startswith('s3://'):
        settings = get_settings()
        collection = str((scene.metadata_json or {}).get('collection') or settings.cdse_collection_s2_l2a)
        item_url = (
            f"{settings.cdse_stac_url.rstrip('/')}/collections/{collection}"
            f"/items/{scene.scene_identifier}"
        )
        try:
            with httpx.Client(timeout=settings.cdse_timeout_seconds) as client:
                resp = client.get(item_url)
                resp.raise_for_status()
                item_json = resp.json()
        except (httpx.RequestError, httpx.HTTPStatusError, ValueError) as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f'Failed to resolve HTTPS OData download URL for S3 asset {matched_key}: {exc}',
            ) from exc

        remote_asset = (item_json.get('assets') or {}).get(matched_key) or {}
        resolved = ((remote_asset.get('alternate') or {}).get('https') or {}).get('href')
        if isinstance(resolved, str) and resolved.strip():
            return validate_https_download_url(resolved)

        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"CDSE STAC item does not expose an alternate HTTPS download URL for '{matched_key}'.",
        )

    raise HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        detail=f"Asset '{matched_key}' has no resolvable HTTPS or S3 reference.",
    )


resolve_b02_download_url = resolve_asset_download_url


@contextmanager
def _stream_with_trusted_redirects(
    client: httpx.Client,
    url: str,
    access_token: str,
    *,
    max_redirects: int = 5,
) -> Iterator[httpx.Response]:
    current_url = validate_https_download_url(url)
    for _ in range(max_redirects + 1):
        host = urlparse(current_url).hostname
        headers = {'Authorization': f'Bearer {access_token}'} if _is_trusted_cdse_host(host) else {}
        with client.stream(
            'GET',
            current_url,
            headers=headers,
            follow_redirects=False,
        ) as response:
            if response.status_code in (301, 302, 303, 307, 308):
                location = response.headers.get('Location') or response.headers.get('location')
                if not location:
                    raise HTTPException(
                        status_code=status.HTTP_502_BAD_GATEWAY,
                        detail='CDSE download redirect response is missing a Location header.',
                    )
                current_url = validate_https_download_url(urljoin(current_url, location))
                continue
            yield response
            return

    raise HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail='Exceeded maximum redirect hops while downloading B02 from CDSE.',
    )


def _resolve_requested_band(asset_key: str) -> str:
    cleaned = asset_key.strip()
    upper = cleaned.upper()
    for band, aliases in SUPPORTED_BAND_KEYS.items():
        if cleaned == band or upper == band or cleaned in aliases or upper.startswith(f'{band}_'):
            return band
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=(
            f"Unsupported band '{asset_key}'. Permitted bands: "
            'B02, B03, B04, B06, B08, B11, SCL.'
        ),
    )


class RasterDownloadService:
    def download_b02(
        self,
        db: Session,
        *,
        scene_id: str,
        asset_key: str,
    ) -> AssetDownloadResponse:
        return self.download_asset(db, scene_id=scene_id, asset_key=asset_key)

    def download_asset(
        self,
        db: Session,
        *,
        scene_id: str,
        asset_key: str,
    ) -> AssetDownloadResponse:
        normalized_req = asset_key.strip()
        band = _resolve_requested_band(normalized_req)

        scene = _scene_repo.get_by_id_or_identifier(db, scene_id)
        if scene is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Satellite scene '{scene_id}' not found.",
            )

        meta = scene.metadata_json or {}
        assets_dict = meta.get('assets') if isinstance(meta.get('assets'), dict) else {}

        matched_key: str | None = None
        if normalized_req in assets_dict and isinstance(assets_dict[normalized_req], dict):
            candidate_asset = assets_dict[normalized_req]
            if not asset_matches_expected_gsd(band, normalized_req, candidate_asset):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=(
                        f"Refusing to download '{normalized_req}' for {band}: "
                        'incorrect native resolution (e.g. B11_60m is not a substitute for B11_20m).'
                    ),
                )
            matched_key = normalized_req
        else:
            selected_key, _selected_asset, select_msg = select_stac_asset_for_band(
                band, SUPPORTED_BAND_KEYS[band], assets_dict
            )
            matched_key = selected_key
            if matched_key is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=select_msg or f'No {band} STAC asset metadata found for this scene.',
                )

        asset_meta = assets_dict[matched_key]
        asset_status, validation_msg = _validate_asset(
            asset_meta.get('href'), asset_meta.get('type')
        )
        if asset_status != 'available':
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f'{band} asset is {asset_status}: {validation_msg}',
            )

        safe_scene_dir = _sanitize_segment(scene.scene_identifier)
        scene_dir = _get_storage_root() / safe_scene_dir
        final_path = scene_dir / f'{band}.jp2'
        tmp_path = scene_dir / f'{band}.jp2.tmp'
        rel_storage_path = f'{safe_scene_dir}/{band}.jp2'

        downloads_dict = meta.get('downloads') if isinstance(meta.get('downloads'), dict) else {}
        existing_dl = downloads_dict.get(band) if isinstance(downloads_dict.get(band), dict) else {}
        if existing_dl.get('status') == 'completed' and final_path.exists():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Asset {band} ({matched_key}) is already downloaded for scene '{scene.scene_identifier}'.",
            )

        flight_key = (str(scene.id), band)
        with _in_flight_lock:
            if flight_key in _active_downloads or existing_dl.get('status') == 'downloading':
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Download for {band} is already in progress for scene '{scene.scene_identifier}'.",
                )
            _active_downloads.add(flight_key)

        try:
            # Acquire OAuth2 token first (fails cleanly with 503/401 if credentials missing/invalid)
            access_token = cdse_auth_service.get_access_token()
            download_url = resolve_asset_download_url(scene, matched_key, asset_meta)

            scene_dir.mkdir(parents=True, exist_ok=True)

            _persist_download_record(
                db,
                scene,
                band,
                {
                    'scene_id': str(scene.id),
                    'band': band,
                    'asset_key': matched_key,
                    'status': 'pending',
                    'file_path': rel_storage_path,
                    'file_size_bytes': None,
                    'sha256': None,
                    'downloaded_at_utc': None,
                    'provider': CDSE_DOWNLOAD_PROVIDER,
                    'error_message': None,
                },
            )

            _persist_download_record(
                db,
                scene,
                band,
                {
                    'scene_id': str(scene.id),
                    'band': band,
                    'asset_key': matched_key,
                    'status': 'downloading',
                    'file_path': rel_storage_path,
                    'file_size_bytes': None,
                    'sha256': None,
                    'downloaded_at_utc': None,
                    'provider': CDSE_DOWNLOAD_PROVIDER,
                    'error_message': None,
                },
            )

            settings = get_settings()
            timeout = httpx.Timeout(
                connect=settings.cdse_download_connect_timeout_seconds,
                read=settings.cdse_download_read_timeout_seconds,
                write=30.0,
                pool=15.0,
            )

            try:
                sha256_hash = hashlib.sha256()
                expected_size: int | None = None
                retried_auth = False

                with httpx.Client(timeout=timeout, follow_redirects=False) as client:
                    while True:
                        with _stream_with_trusted_redirects(
                            client,
                            download_url,
                            access_token,
                        ) as response:
                            if response.status_code == 401 and not retried_auth:
                                retried_auth = True
                                access_token = cdse_auth_service.get_access_token(force_refresh=True)
                                continue
                            if response.status_code in (401, 403):
                                raise HTTPException(
                                    status_code=status.HTTP_401_UNAUTHORIZED,
                                    detail=f'CDSE rejected the access token while downloading {band}.',
                                )
                            response.raise_for_status()

                            cl_header = response.headers.get('Content-Length')
                            if cl_header and cl_header.isdigit():
                                expected_size = int(cl_header)

                            with tmp_path.open('wb') as f:
                                for chunk in response.iter_bytes(chunk_size=65536):
                                    if chunk:
                                        f.write(chunk)
                                        sha256_hash.update(chunk)
                            break

                actual_size = validate_jp2_file(tmp_path, expected_size=expected_size)
                os.replace(tmp_path, final_path)
                digest = sha256_hash.hexdigest()
                now_utc = datetime.now(timezone.utc)

                _persist_download_record(
                    db,
                    scene,
                    band,
                    {
                        'scene_id': str(scene.id),
                        'band': band,
                        'asset_key': matched_key,
                        'status': 'completed',
                        'file_path': rel_storage_path,
                        'file_size_bytes': actual_size,
                        'sha256': digest,
                        'downloaded_at_utc': now_utc.isoformat(),
                        'provider': CDSE_DOWNLOAD_PROVIDER,
                        'error_message': None,
                    },
                )

                return AssetDownloadResponse(
                    scene_id=scene.id,
                    scene_identifier=scene.scene_identifier,
                    band=band,
                    asset_key=matched_key,
                    status='completed',
                    file_size_bytes=actual_size,
                    sha256=digest,
                    downloaded_at_utc=now_utc,
                    provider=CDSE_DOWNLOAD_PROVIDER,
                    imagery_downloaded=True,
                    error_message=None,
                )

            except HTTPException as exc:
                if tmp_path.exists():
                    tmp_path.unlink(missing_ok=True)
                _persist_download_record(
                    db,
                    scene,
                    band,
                    {
                        'scene_id': str(scene.id),
                        'band': band,
                        'asset_key': matched_key,
                        'status': 'failed',
                        'file_path': rel_storage_path,
                        'file_size_bytes': None,
                        'sha256': None,
                        'downloaded_at_utc': None,
                        'provider': CDSE_DOWNLOAD_PROVIDER,
                        'error_message': str(exc.detail),
                    },
                )
                raise
            except (httpx.RequestError, httpx.HTTPStatusError, ValueError, OSError) as exc:
                if tmp_path.exists():
                    tmp_path.unlink(missing_ok=True)
                err_msg = f'{band} raster download failed: {exc}'
                _persist_download_record(
                    db,
                    scene,
                    band,
                    {
                        'scene_id': str(scene.id),
                        'band': band,
                        'asset_key': matched_key,
                        'status': 'failed',
                        'file_path': rel_storage_path,
                        'file_size_bytes': None,
                        'sha256': None,
                        'downloaded_at_utc': None,
                        'provider': CDSE_DOWNLOAD_PROVIDER,
                        'error_message': err_msg,
                    },
                )
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail=err_msg,
                ) from exc
        finally:
            with _in_flight_lock:
                _active_downloads.discard(flight_key)


raster_download_service = RasterDownloadService()
