"""Coastal Sentinel-2 L2A STAC discovery and transparent engineering suitability ranking."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
from fastapi import HTTPException, status
from shapely.geometry import shape
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.satellite_scene import SatelliteScene
from app.repositories.scene_repo import SceneRepository
from app.services.coastal_aoi import CoastalAOI, coastal_aoi_service
from app.services.satellite_ingestion import (
    CDSE_PROVIDER_LABEL,
    DOWNLOADABLE_BAND_KEYS,
    TARGET_SENTINEL2_BANDS,
    _validate_asset,
    parse_stac_item,
    select_stac_asset_for_band,
)

# Transparent engineering ranking weights (NOT a calibrated scientific suitability score).
SUITABILITY_WEIGHTS: dict[str, float] = {
    'cloud_cover': 0.30,
    'aoi_coverage': 0.25,
    'offshore_coverage': 0.25,
    'band_completeness': 0.15,
    'recency': 0.05,
}

SUITABILITY_DISCLAIMER = (
    'Engineering ranking heuristic only (not a calibrated scientific suitability index). '
    'STAC eo:cloud_cover reflects tile-level cloud metadata and is kept separate from '
    'post-acquisition AOI-specific SCL cloud/shadow/water statistics.'
)

_scene_repo = SceneRepository()


def build_coastal_stac_payload(
    *,
    aoi: CoastalAOI,
    date_from: datetime,
    date_to: datetime,
    max_cloud_cover: float,
    limit: int,
    collection: str = 'sentinel-2-l2a',
    next_token: str | None = None,
) -> dict[str, Any]:
    dt_from_iso = date_from.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    dt_to_iso = date_to.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    payload: dict[str, Any] = {
        'collections': [collection],
        'intersects': aoi.geojson_geometry,
        'datetime': f'{dt_from_iso}/{dt_to_iso}',
        'limit': limit,
        'sortby': [{'field': 'properties.datetime', 'direction': 'desc'}],
        'query': {
            'eo:cloud_cover': {'lte': max_cloud_cover},
        },
    }
    if next_token:
        payload['next'] = next_token
    return payload


def parse_coastal_stac_item(item: dict[str, Any], *, collection: str) -> dict[str, Any]:
    parsed = parse_stac_item(item, collection=collection)
    props = item.get('properties') or {}
    meta = parsed['metadata_json']

    # Extract processing baseline & product identifier when present in STAC properties.
    product_id = props.get('s2:product_uri') or props.get('product:type') or parsed['scene_identifier']
    baseline = (
        props.get('s2:processing_baseline')
        or props.get('processing:version')
        or _extract_baseline_from_id(parsed['scene_identifier'])
    )
    meta['product_identifier'] = str(product_id)
    meta['processing_baseline'] = str(baseline) if baseline is not None else None
    meta['processing_level'] = str(props.get('processing:level') or 'L2A')

    band_resolutions: dict[str, int | None] = {}
    available_bands: list[str] = []
    missing_bands: list[str] = []
    assets_dict = meta.get('assets') or {}
    for band, cand_keys in TARGET_SENTINEL2_BANDS:
        key, asset, _ = select_stac_asset_for_band(band, cand_keys, assets_dict)
        if key and asset:
            href = asset.get('alternate_https_href') or asset.get('href')
            st_status, _ = _validate_asset(href, asset.get('type'))
            if st_status == 'available':
                available_bands.append(band)
                band_resolutions[band] = asset.get('gsd')
            else:
                missing_bands.append(band)
        else:
            missing_bands.append(band)

    meta['band_resolutions'] = band_resolutions
    meta['available_bands'] = available_bands
    meta['missing_bands'] = missing_bands
    return parsed


def _extract_baseline_from_id(scene_identifier: str) -> str | None:
    for part in scene_identifier.split('_'):
        if len(part) == 5 and part.startswith('N') and part[1:].isdigit():
            return f'{part[1:3]}.{part[3:]}'
    return None


def evaluate_scene_suitability(
    *,
    aoi: CoastalAOI,
    footprint_geojson: dict[str, Any] | None,
    cloud_cover_pct: float | None,
    acquired_at_utc: datetime,
    available_bands: list[str],
    date_from: datetime,
    date_to: datetime,
) -> dict[str, Any]:
    """Compute a transparent engineering ranking heuristic for a coastal Sentinel-2 scene."""
    if footprint_geojson:
        geom = shape(footprint_geojson)
        if not geom.is_valid:
            geom = geom.buffer(0)
        aoi_poly = aoi.polygon
        offshore_poly = aoi.offshore_polygon
        aoi_intersection_pct = (
            round((geom.intersection(aoi_poly).area / aoi_poly.area) * 100.0, 2)
            if aoi_poly.area > 0
            else 0.0
        )
        offshore_intersection_pct = (
            round((geom.intersection(offshore_poly).area / offshore_poly.area) * 100.0, 2)
            if offshore_poly.area > 0
            else 0.0
        )
    else:
        aoi_intersection_pct = 0.0
        offshore_intersection_pct = 0.0

    # 1. Tile-level cloud score (0..1; lower cloud = higher score)
    cloud_score = (
        max(0.0, min(1.0, 1.0 - (float(cloud_cover_pct) / 100.0)))
        if cloud_cover_pct is not None
        else 0.5
    )

    # 2. AOI & offshore coverage scores (0..1)
    aoi_score = max(0.0, min(1.0, aoi_intersection_pct / 100.0))
    offshore_score = max(0.0, min(1.0, offshore_intersection_pct / 100.0))

    # 3. Required downloadable band completeness (B02, B03, B04, B06, B08, B11, SCL)
    required_set = set(DOWNLOADABLE_BAND_KEYS)
    present_required = sorted(required_set.intersection(set(available_bands)))
    missing_required = sorted(required_set.difference(set(available_bands)))
    band_score = len(present_required) / len(required_set) if required_set else 0.0

    # 4. Recency within requested window (0..1)
    span_seconds = max(1.0, (date_to - date_from).total_seconds())
    age_from_start = max(0.0, (acquired_at_utc - date_from).total_seconds())
    recency_score = max(0.0, min(1.0, age_from_start / span_seconds))

    weighted_score = (
        SUITABILITY_WEIGHTS['cloud_cover'] * cloud_score
        + SUITABILITY_WEIGHTS['aoi_coverage'] * aoi_score
        + SUITABILITY_WEIGHTS['offshore_coverage'] * offshore_score
        + SUITABILITY_WEIGHTS['band_completeness'] * band_score
        + SUITABILITY_WEIGHTS['recency'] * recency_score
    )

    has_meaningful_offshore = offshore_intersection_pct >= 25.0
    if has_meaningful_offshore and len(missing_required) == 0 and (cloud_cover_pct is None or cloud_cover_pct <= 25.0):
        tier = 'recommended'
    elif offshore_intersection_pct > 0.0 and len(present_required) >= 4:
        tier = 'acceptable'
    else:
        tier = 'limited'

    return {
        'engineering_rank_score': round(weighted_score * 100.0, 2),
        'suitability_tier': tier,
        'is_calibrated_suitability_score': False,
        'is_engineering_heuristic': True,
        'has_meaningful_offshore_coverage': has_meaningful_offshore,
        'aoi_intersection_pct': aoi_intersection_pct,
        'offshore_intersection_pct': offshore_intersection_pct,
        'tile_cloud_cover_pct': cloud_cover_pct,
        'required_bands_present': present_required,
        'required_bands_missing': missing_required,
        'weights': dict(SUITABILITY_WEIGHTS),
        'component_scores': {
            'cloud_cover_score': round(cloud_score, 4),
            'aoi_coverage_score': round(aoi_score, 4),
            'offshore_coverage_score': round(offshore_score, 4),
            'band_completeness_score': round(band_score, 4),
            'recency_score': round(recency_score, 4),
        },
        'disclaimer': SUITABILITY_DISCLAIMER,
    }


class CoastalStacClient:
    def search_aoi_scenes(
        self,
        *,
        aoi: CoastalAOI,
        date_from: datetime,
        date_to: datetime,
        max_cloud_cover: float,
        limit: int,
        max_pages: int = 2,
    ) -> list[dict[str, Any]]:
        settings = get_settings()
        search_url = f"{settings.cdse_stac_url.rstrip('/')}/search"
        features: list[dict[str, Any]] = []
        next_token: str | None = None

        try:
            with httpx.Client(timeout=settings.cdse_timeout_seconds) as client:
                for _ in range(max_pages):
                    payload = build_coastal_stac_payload(
                        aoi=aoi,
                        date_from=date_from,
                        date_to=date_to,
                        max_cloud_cover=max_cloud_cover,
                        limit=limit,
                        collection=settings.cdse_collection_s2_l2a,
                        next_token=next_token,
                    )
                    resp = client.post(search_url, json=payload)
                    resp.raise_for_status()
                    data = resp.json()
                    page_features = data.get('features')
                    if not isinstance(page_features, list):
                        raise HTTPException(
                            status_code=status.HTTP_502_BAD_GATEWAY,
                            detail='Unexpected STAC response format from Copernicus Data Space.',
                        )
                    features.extend(page_features)
                    next_link = next(
                        (
                            lnk
                            for lnk in (data.get('links') or [])
                            if isinstance(lnk, dict) and lnk.get('rel') == 'next'
                        ),
                        None,
                    )
                    next_token = (
                        (next_link.get('body') or {}).get('next')
                        if isinstance(next_link, dict)
                        else None
                    )
                    if not next_token or len(features) >= limit:
                        break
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

        return features[:limit]


class CoastalSceneDiscoveryService:
    def __init__(self, stac_client: CoastalStacClient | None = None) -> None:
        self._stac_client = stac_client or CoastalStacClient()

    def search_coastal_scenes(
        self,
        db: Session,
        *,
        aoi_id: str,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        max_cloud_cover: float = 35.0,
        limit: int = 20,
        offset: int = 0,
        persist_metadata: bool = True,
    ) -> dict[str, Any]:
        aoi = coastal_aoi_service.get_aoi(aoi_id)
        now_utc = datetime.now(timezone.utc)
        dt_to = (date_to or now_utc).astimezone(timezone.utc)
        dt_from = (date_from or (dt_to - timedelta(days=45))).astimezone(timezone.utc)
        if dt_from > dt_to:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail='date_from must be earlier than or equal to date_to.',
            )

        settings = get_settings()
        fetch_limit = min(100, limit + offset)
        raw_items = self._stac_client.search_aoi_scenes(
            aoi=aoi,
            date_from=dt_from,
            date_to=dt_to,
            max_cloud_cover=max_cloud_cover,
            limit=fetch_limit,
        )

        parsed_records: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        for item in raw_items:
            parsed = parse_coastal_stac_item(item, collection=settings.cdse_collection_s2_l2a)
            sid = parsed['scene_identifier']
            if sid in seen_ids:
                continue
            seen_ids.add(sid)
            parsed['metadata_json']['coastal_aoi_id'] = aoi.aoi_id
            parsed_records.append(parsed)

        if persist_metadata and parsed_records:
            inserted_count, skipped_count, stored_scenes = _scene_repo.upsert_discovered_scenes(
                db, parsed_records
            )
            scene_by_id = {sc.scene_identifier: sc for sc in stored_scenes}
        else:
            inserted_count = 0
            skipped_count = 0
            existing = list(
                db.scalars(
                    select(SatelliteScene).where(
                        SatelliteScene.scene_identifier.in_(
                            [r['scene_identifier'] for r in parsed_records]
                        )
                    )
                ).all()
            ) if parsed_records else []
            scene_by_id = {sc.scene_identifier: sc for sc in existing}

        ranked: list[dict[str, Any]] = []
        for rec in parsed_records:
            sid = rec['scene_identifier']
            db_scene = scene_by_id.get(sid)
            meta = (db_scene.metadata_json if db_scene else rec['metadata_json']) or {}
            footprint = None
            if db_scene and db_scene.footprint_geom is not None:
                from app.repositories.spatial import geom_to_geojson

                footprint = geom_to_geojson(db_scene.footprint_geom)
            else:
                from shapely import wkt

                geom_obj = wkt.loads(rec['footprint_wkt'])
                footprint = {
                    'type': 'Polygon',
                    'coordinates': [list(geom_obj.exterior.coords)],
                }

            suitability = evaluate_scene_suitability(
                aoi=aoi,
                footprint_geojson=footprint,
                cloud_cover_pct=rec['cloud_cover_pct'],
                acquired_at_utc=rec['acquired_at_utc'],
                available_bands=list(meta.get('available_bands') or []),
                date_from=dt_from,
                date_to=dt_to,
            )

            downloads = meta.get('downloads') or {}
            downloaded_bands = sorted(
                b for b, info in downloads.items()
                if isinstance(info, dict) and info.get('status') == 'completed'
            )

            ranked.append(
                {
                    'id': str(db_scene.id) if db_scene else None,
                    'scene_identifier': sid,
                    'aoi_id': aoi.aoi_id,
                    'aoi_name': aoi.name,
                    'sensor': rec['sensor'],
                    'platform': rec['platform'],
                    'acquired_at_utc': rec['acquired_at_utc'].isoformat(),
                    'cloud_cover_pct': rec['cloud_cover_pct'],
                    'processing_level': meta.get('processing_level') or rec['processing_level'],
                    'processing_baseline': meta.get('processing_baseline'),
                    'mgrs_tile': meta.get('mgrs_tile'),
                    'product_identifier': meta.get('product_identifier') or sid,
                    'provider': CDSE_PROVIDER_LABEL,
                    'footprint_geojson': footprint,
                    'available_bands': list(meta.get('available_bands') or []),
                    'missing_bands': list(meta.get('missing_bands') or []),
                    'band_resolutions': dict(meta.get('band_resolutions') or {}),
                    'downloaded_bands': downloaded_bands,
                    'imagery_downloaded': bool(meta.get('imagery_downloaded', False)),
                    'suitability': suitability,
                }
            )

        ranked.sort(
            key=lambda s: (
                s['suitability']['engineering_rank_score'],
                s['acquired_at_utc'],
            ),
            reverse=True,
        )

        total = len(ranked)
        paged = ranked[offset : offset + limit]
        return {
            'aoi': {
                'aoi_id': aoi.aoi_id,
                'name': aoi.name,
                'region': aoi.region,
                'basin': aoi.basin,
                'bbox': list(aoi.bbox),
                'offshore_marine_bbox': list(aoi.offshore_marine_bbox),
            },
            'date_from': dt_from.isoformat(),
            'date_to': dt_to.isoformat(),
            'max_cloud_cover': max_cloud_cover,
            'provider': CDSE_PROVIDER_LABEL,
            'discovered_count': total,
            'inserted_count': inserted_count,
            'skipped_count': skipped_count,
            'limit': limit,
            'offset': offset,
            'scenes': paged,
        }


coastal_scene_discovery_service = CoastalSceneDiscoveryService()
