"""Copernicus Data Space Ecosystem (CDSE) STAC v1 Sentinel-2 discovery & metadata ingestion.

Official STAC API:
- Base URL: https://stac.dataspace.copernicus.eu/v1
- Search endpoint: POST /search
- Collection: sentinel-2-l2a

Note: This module discovers and stores scene metadata only. It does NOT download
raster imagery and does NOT create ML debris detections.
"""

from datetime import datetime, timedelta, timezone
import re
from typing import Any
from urllib.parse import urlparse

import httpx
from fastapi import HTTPException, status
from geoalchemy2.shape import to_shape
from shapely.geometry import MultiPolygon, Polygon, shape
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.satellite_scene import SatelliteScene
from app.repositories.basin_repo import BasinRepository
from app.repositories.scene_repo import SceneRepository
from app.repositories.spatial import geom_to_geojson
from app.schemas.common import PaginationMeta
from app.schemas.scene import (
    AssetStatusLiteral,
    SatelliteSceneResponse,
    SceneAssetDetail,
    SceneAssetsResponse,
    SceneDiscoverRequest,
    SceneDiscoverResponse,
    SceneListResponse,
    SceneValidationLiteral,
)

# Catalog bands for STAC inspection. Aliases prefer native GSD (10 m or 20 m).
# Incorrect-resolution products (e.g. B11_60m) are never accepted silently.
TARGET_SENTINEL2_BANDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ('B02', ('B02_10m', 'B02')),
    ('B03', ('B03_10m', 'B03')),
    ('B04', ('B04_10m', 'B04')),
    ('B06', ('B06_20m', 'B06')),
    ('B08', ('B08_10m', 'B08')),
    ('B11', ('B11_20m', 'B11')),
    ('SCL', ('SCL_20m', 'SCL')),
    ('TCI', ('TCI_10m', 'TCI')),
)

EXPECTED_NATIVE_GSD_M: dict[str, int] = {
    'B02': 10,
    'B03': 10,
    'B04': 10,
    'B06': 20,
    'B08': 10,
    'B11': 20,
    'SCL': 20,
    'TCI': 10,
}

# Downloadable reflectance / classification rasters (TCI is catalog-only).
DOWNLOADABLE_BAND_KEYS: tuple[str, ...] = ('B02', 'B03', 'B04', 'B06', 'B08', 'B11', 'SCL')

SUPPORTED_MEDIA_TYPES = {
    'image/jp2',
    'image/tiff',
    'image/tiff; application=geotiff',
    'image/tiff; application=geotiff; profile=cloud-optimized',
}

_GSD_ROLE_RE = re.compile(r'gsd:(\d+)m', re.IGNORECASE)
_KEY_RES_RE = re.compile(r'_(\d+)m$', re.IGNORECASE)

CDSE_PROVIDER_LABEL = 'Copernicus Data Space Ecosystem (STAC v1)'

_basin_repo = BasinRepository()
_scene_repo = SceneRepository()


def _to_scene_response(scene: SatelliteScene) -> SatelliteSceneResponse:
    meta = scene.metadata_json or {}
    assets_meta = meta.get('assets', {})
    asset_keys = list(assets_meta.keys()) if isinstance(assets_meta, dict) else []
    return SatelliteSceneResponse(
        id=scene.id,
        scene_identifier=scene.scene_identifier,
        sensor=scene.sensor,
        platform=scene.platform,
        acquired_at_utc=scene.acquired_at_utc,
        cloud_cover_pct=scene.cloud_cover_pct,
        processing_level=scene.processing_level,
        footprint_geojson=geom_to_geojson(scene.footprint_geom),
        provider=str(meta.get('provider') or CDSE_PROVIDER_LABEL),
        imagery_downloaded=bool(meta.get('imagery_downloaded', False)),
        is_synthetic=bool(meta.get('is_synthetic_demo', False)),
        asset_keys=asset_keys,
        metadata_json=meta,
    )


def _extract_polygon_wkt(geojson_geom: dict[str, Any]) -> str:
    geom = shape(geojson_geom)
    if geom.is_empty or not geom.is_valid:
        geom = geom.buffer(0)
    if isinstance(geom, MultiPolygon):
        geom = max(geom.geoms, key=lambda g: g.area)
    if not isinstance(geom, Polygon) or geom.is_empty:
        raise ValueError('Scene geometry must be a valid non-empty Polygon or MultiPolygon.')

    minx, miny, maxx, maxy = geom.bounds
    if not (-180.0 <= minx <= 180.0 and -180.0 <= maxx <= 180.0):
        raise ValueError('Longitude out of WGS84 bounds [-180, 180].')
    if not (-90.0 <= miny <= 90.0 and -90.0 <= maxy <= 90.0):
        raise ValueError('Latitude out of WGS84 bounds [-90, 90].')

    return str(geom.wkt)


def parse_stac_item(item: dict[str, Any], *, collection: str) -> dict[str, Any]:
    scene_id = item.get('id')
    props = item.get('properties') or {}
    geom = item.get('geometry')
    if not scene_id or not isinstance(props, dict) or not isinstance(geom, dict):
        raise ValueError('STAC item missing required id, properties, or geometry.')

    dt_raw = props.get('datetime')
    if not dt_raw:
        raise ValueError(f'STAC item {scene_id} missing properties.datetime.')
    acquired_at = datetime.fromisoformat(str(dt_raw).replace('Z', '+00:00'))
    if acquired_at.tzinfo is None:
        acquired_at = acquired_at.replace(tzinfo=timezone.utc)

    cloud_raw = props.get('eo:cloud_cover')
    cloud_cover = float(cloud_raw) if cloud_raw is not None else None
    if cloud_cover is not None and not (0.0 <= cloud_cover <= 100.0):
        raise ValueError(f'STAC item {scene_id} has invalid cloud cover {cloud_cover}.')

    platform_raw = str(props.get('platform') or 'sentinel-2').strip()
    platform = (
        'Sentinel-2A'
        if platform_raw.lower() == 'sentinel-2a'
        else 'Sentinel-2B'
        if platform_raw.lower() == 'sentinel-2b'
        else 'Sentinel-2C'
        if platform_raw.lower() == 'sentinel-2c'
        else platform_raw
    )

    footprint_wkt = _extract_polygon_wkt(geom)

    raw_assets = item.get('assets') or {}
    assets_summary: dict[str, Any] = {}
    if isinstance(raw_assets, dict):
        for key, asset in raw_assets.items():
            if isinstance(asset, dict):
                alt_https = (
                    (asset.get('alternate') or {}).get('https') or {}
                )
                assets_summary[key] = {
                    'title': asset.get('title'),
                    'type': asset.get('type'),
                    'roles': asset.get('roles', []),
                    'gsd': asset.get('gsd'),
                    'file_size': asset.get('file:size'),
                    'href': asset.get('href'),
                    'alternate_https_href': alt_https.get('href')
                    if isinstance(alt_https, dict)
                    else None,
                }

    return {
        'scene_identifier': str(scene_id),
        'sensor': 'Sentinel-2 MSI',
        'platform': platform,
        'acquired_at_utc': acquired_at,
        'cloud_cover_pct': cloud_cover,
        'processing_level': 'L2A',
        'footprint_wkt': footprint_wkt,
        'metadata_json': {
            'provider': CDSE_PROVIDER_LABEL,
            'collection': collection,
            'imagery_downloaded': False,
            'is_synthetic_demo': False,
            'stac_id': str(scene_id),
            'mgrs_tile': props.get('grid:code') or props.get('s2:mgrs_tile'),
            'assets': assets_summary,
        },
    }


class CdseStacClient:
    def search_sentinel2_l2a(
        self,
        *,
        bbox: tuple[float, float, float, float],
        date_from: datetime,
        date_to: datetime,
        max_cloud_cover: float,
        limit: int,
    ) -> list[dict[str, Any]]:
        settings = get_settings()
        search_url = f"{settings.cdse_stac_url.rstrip('/')}/search"

        dt_from_iso = date_from.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        dt_to_iso = date_to.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')

        payload = {
            'collections': [settings.cdse_collection_s2_l2a],
            'bbox': [bbox[0], bbox[1], bbox[2], bbox[3]],
            'datetime': f'{dt_from_iso}/{dt_to_iso}',
            'limit': limit,
            'query': {
                'eo:cloud_cover': {'lte': max_cloud_cover},
            },
        }

        try:
            with httpx.Client(timeout=settings.cdse_timeout_seconds) as client:
                response = client.post(search_url, json=payload)
                response.raise_for_status()
                data = response.json()
        except httpx.TimeoutException as exc:
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail=f'Copernicus STAC API timed out after {settings.cdse_timeout_seconds}s.',
            ) from exc
        except httpx.HTTPStatusError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f'Copernicus STAC API returned HTTP {exc.response.status_code}.',
            ) from exc
        except (httpx.RequestError, ValueError) as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f'Failed to query Copernicus STAC API: {exc}',
            ) from exc

        features = data.get('features')
        if not isinstance(features, list):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail='Unexpected STAC response format from Copernicus Data Space.',
            )
        return features


class SatelliteIngestionService:
    def __init__(self, stac_client: CdseStacClient | None = None) -> None:
        self._stac_client = stac_client or CdseStacClient()

    def list_scenes(
        self,
        db: Session,
        *,
        basin_id: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        max_cloud_cover: float | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> SceneListResponse:
        items, total = _scene_repo.list_filtered(
            db,
            basin_id=basin_id,
            date_from=date_from,
            date_to=date_to,
            max_cloud_cover=max_cloud_cover,
            limit=limit,
            offset=offset,
        )
        return SceneListResponse(
            items=[_to_scene_response(s) for s in items],
            pagination=PaginationMeta(total=total, limit=limit, offset=offset),
        )

    def discover_and_ingest(
        self,
        db: Session,
        payload: SceneDiscoverRequest,
    ) -> SceneDiscoverResponse:
        basin = _basin_repo.get_by_id(db, payload.basin_id)
        if basin is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Basin '{payload.basin_id}' not found.",
            )

        now = datetime.now(timezone.utc)
        date_to = payload.date_to or now
        date_from = payload.date_from or (date_to - timedelta(days=14))
        if date_from > date_to:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail='date_from must be earlier than or equal to date_to.',
            )

        basin_geom = to_shape(basin.boundary_geom)
        minx, miny, maxx, maxy = basin_geom.bounds

        settings = get_settings()
        raw_features = self._stac_client.search_sentinel2_l2a(
            bbox=(minx, miny, maxx, maxy),
            date_from=date_from,
            date_to=date_to,
            max_cloud_cover=payload.max_cloud_cover,
            limit=payload.limit,
        )

        parsed_records: list[dict[str, Any]] = []
        for feat in raw_features:
            try:
                parsed_records.append(
                    parse_stac_item(feat, collection=settings.cdse_collection_s2_l2a)
                )
            except ValueError:
                continue

        inserted_count, skipped_count, scenes = _scene_repo.upsert_discovered_scenes(
            db, parsed_records
        )

        return SceneDiscoverResponse(
            basin_id=basin.id,
            provider=CDSE_PROVIDER_LABEL,
            collection=settings.cdse_collection_s2_l2a,
            date_from=date_from,
            date_to=date_to,
            max_cloud_cover=payload.max_cloud_cover,
            discovered_count=len(parsed_records),
            inserted_count=inserted_count,
            skipped_count=skipped_count,
            scenes=[_to_scene_response(s) for s in scenes],
        )

    def inspect_scene_assets(self, db: Session, scene_id: str) -> SceneAssetsResponse:
        scene = _scene_repo.get_by_id_or_identifier(db, scene_id)
        if scene is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Satellite scene '{scene_id}' not found.",
            )

        meta = scene.metadata_json or {}
        raw_assets = meta.get('assets')
        assets_dict = raw_assets if isinstance(raw_assets, dict) else {}
        downloads_dict = meta.get('downloads') if isinstance(meta.get('downloads'), dict) else {}

        inspected: list[SceneAssetDetail] = []
        counts = {'available': 0, 'missing': 0, 'invalid': 0, 'unsupported': 0}

        for band, candidate_keys in TARGET_SENTINEL2_BANDS:
            matched_key, matched_asset, reject_msg = select_stac_asset_for_band(
                band, candidate_keys, assets_dict
            )

            if matched_asset is None or matched_key is None:
                counts['missing'] += 1
                inspected.append(
                    SceneAssetDetail(
                        band=band,
                        status='missing',
                        validation_message=reject_msg or f'No STAC asset found for band {band}.',
                    )
                )
                continue

            href = matched_asset.get('href')
            media_type = matched_asset.get('type')
            title = matched_asset.get('title')
            roles = matched_asset.get('roles')
            roles_list = [str(r) for r in roles] if isinstance(roles, list) else []
            resolution_m = _infer_resolution_m(matched_key, matched_asset, roles_list)

            asset_status, validation_msg = _validate_asset(href, media_type)
            counts[asset_status] += 1
            dl_info = downloads_dict.get(band) if isinstance(downloads_dict.get(band), dict) else {}
            dl_status = str(dl_info.get('status') or 'not_downloaded')
            if dl_status not in ('not_downloaded', 'pending', 'downloading', 'completed', 'failed'):
                dl_status = 'not_downloaded'
            inspected.append(
                SceneAssetDetail(
                    band=band,
                    asset_key=matched_key,
                    status=asset_status,
                    url=str(href) if isinstance(href, str) and asset_status != 'invalid' else None,
                    media_type=str(media_type) if media_type is not None else None,
                    title=str(title) if title is not None else None,
                    roles=roles_list,
                    resolution_m=resolution_m,
                    validation_message=validation_msg,
                    download_status=dl_status,  # type: ignore[arg-type]
                    file_size_bytes=dl_info.get('file_size_bytes'),
                    sha256=dl_info.get('sha256'),
                    downloaded_at_utc=dl_info.get('downloaded_at_utc'),
                    download_error=dl_info.get('error_message'),
                )
            )

        overall_status: SceneValidationLiteral
        if not assets_dict:
            overall_status = 'empty'
        elif counts['available'] == len(TARGET_SENTINEL2_BANDS):
            overall_status = 'valid'
        elif counts['available'] > 0:
            overall_status = 'partial'
        else:
            overall_status = 'invalid'

        return SceneAssetsResponse(
            scene_id=scene.id,
            scene_identifier=scene.scene_identifier,
            sensor=scene.sensor,
            platform=scene.platform,
            collection=str(meta.get('collection') or 'sentinel-2-l2a'),
            provider=str(meta.get('provider') or CDSE_PROVIDER_LABEL),
            acquired_at_utc=scene.acquired_at_utc,
            cloud_cover_pct=scene.cloud_cover_pct,
            imagery_downloaded=bool(meta.get('imagery_downloaded', False)),
            is_synthetic=bool(meta.get('is_synthetic_demo', False)),
            validation_status=overall_status,
            available_count=counts['available'],
            missing_count=counts['missing'],
            invalid_count=counts['invalid'],
            unsupported_count=counts['unsupported'],
            provenance_note=(
                'Metadata Only — STAC asset references are validated without downloading raster imagery.'
            ),
            assets=inspected,
        )


def _infer_resolution_m(
    asset_key: str,
    asset: dict[str, Any],
    roles: list[str],
) -> int | None:
    gsd = asset.get('gsd')
    if isinstance(gsd, (int, float)) and gsd > 0:
        return int(gsd)
    for role in roles:
        m = _GSD_ROLE_RE.search(role)
        if m:
            return int(m.group(1))
    km = _KEY_RES_RE.search(asset_key)
    if km:
        return int(km.group(1))
    return None


def asset_matches_expected_gsd(band: str, asset_key: str, asset: dict[str, Any]) -> bool:
    """Return True if the asset is the expected native Sentinel-2 GSD for this band."""
    expected = EXPECTED_NATIVE_GSD_M.get(band)
    if expected is None:
        return True
    roles = asset.get('roles')
    roles_list = [str(r) for r in roles] if isinstance(roles, list) else []
    inferred = _infer_resolution_m(asset_key, asset, roles_list)
    if inferred is None:
        # Bare aliases such as "B11" without gsd metadata are treated as the native product.
        return not _KEY_RES_RE.search(asset_key)
    return inferred == expected


def select_stac_asset_for_band(
    band: str,
    candidate_keys: tuple[str, ...],
    assets_dict: dict[str, Any],
) -> tuple[str | None, dict[str, Any] | None, str | None]:
    """Pick the native-GSD STAC asset for a catalog band.

    Returns (matched_key, asset, rejection_message). Wrong-resolution aliases
    such as B11_60m are never selected.
    """
    expected = EXPECTED_NATIVE_GSD_M.get(band)
    rejected: list[str] = []

    for cand in candidate_keys:
        asset = assets_dict.get(cand)
        if not isinstance(asset, dict):
            continue
        if asset_matches_expected_gsd(band, cand, asset):
            return cand, asset, None
        rejected.append(cand)

    prefix = band.upper()
    for key, asset in assets_dict.items():
        if not isinstance(asset, dict):
            continue
        upper = key.upper()
        if upper != prefix and not upper.startswith(f'{prefix}_'):
            continue
        if asset_matches_expected_gsd(band, key, asset):
            return key, asset, None
        rejected.append(key)

    if rejected:
        unique = ', '.join(dict.fromkeys(rejected))
        expected_label = f'{expected}m' if expected is not None else 'native'
        return (
            None,
            None,
            (
                f'No native {expected_label} STAC asset found for band {band}. '
                f'Rejected incorrect-resolution candidate(s): {unique}.'
            ),
        )
    return None, None, f'No STAC asset found for band {band}.'


def _validate_asset(href: Any, media_type: Any) -> tuple[AssetStatusLiteral, str | None]:
    if not isinstance(href, str) or not href.strip():
        return 'invalid', 'Asset URL (href) is missing or empty.'

    parsed = urlparse(href.strip())
    if parsed.scheme not in {'https', 'http', 's3'} or not parsed.netloc or not parsed.path:
        return 'invalid', f"Invalid asset URL scheme or structure ('{parsed.scheme or 'none'}')."

    lower_href = href.lower()
    if parsed.username or parsed.password or any(
        secret_hint in lower_href for secret_hint in ('access_token=', 'client_secret=', 'password=')
    ):
        return 'invalid', 'Asset URL rejected because it contains embedded credentials or tokens.'

    if not isinstance(media_type, str) or not media_type.strip():
        return 'unsupported', 'Asset media type is missing.'

    normalized_type = media_type.split(';')[0].strip().lower()
    if media_type.strip().lower() not in SUPPORTED_MEDIA_TYPES and normalized_type not in {
        'image/jp2',
        'image/tiff',
    }:
        return 'unsupported', f"Unsupported raster media type '{media_type}'."

    return 'available', 'Valid STAC raster asset reference (metadata only).'


satellite_ingestion_service = SatelliteIngestionService()
