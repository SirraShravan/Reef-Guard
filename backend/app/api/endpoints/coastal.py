"""FastAPI endpoints for Milestone 3.6: Coastal AOIs, STAC Discovery, Acquisition & Dataset Prep."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.repositories.scene_repo import SceneRepository
from app.repositories.spatial import geom_to_geojson
from app.services.coastal_aoi import coastal_aoi_service
from app.services.coastal_scene_discovery import (
    coastal_scene_discovery_service,
    evaluate_scene_suitability,
)
from app.services.dataset_preparation import (
    dataset_registry_service,
    render_quality_report_markdown,
    validate_and_prepare_samples,
)
from app.services.raster_downloader import raster_download_service

router = APIRouter(tags=['Coastal Acquisition & Datasets'])

_scene_repo = SceneRepository()

DEFAULT_COASTAL_BANDS = (
    'B02_10m',
    'B03_10m',
    'B04_10m',
    'B08_10m',
    'B06_20m',
    'B11_20m',
    'SCL_20m',
)


class CoastalSceneDownloadRequest(BaseModel):
    bands: list[str] = Field(default_factory=lambda: list(DEFAULT_COASTAL_BANDS))


class DatasetValidationSampleInput(BaseModel):
    sample_id: str
    scene_id: str
    image_path: str
    mask_path: str | None = None
    source_dataset: str = 'marida'
    source_class: str = 'Marine Debris'
    sensor: str = 'Sentinel-2 MSI'
    geographic_region: str = 'Bay of Bengal'
    expected_bands: list[str] = Field(default_factory=list)
    present_bands: list[str] = Field(default_factory=list)


class DatasetValidateRequest(BaseModel):
    samples: list[DatasetValidationSampleInput] = Field(default_factory=list)
    seed: int = Field(default=42, ge=0)


@router.get('/coastal-aois', summary='List Bay of Bengal / Indian coastal Areas of Interest')
def list_coastal_aois() -> dict[str, Any]:
    aois = coastal_aoi_service.list_aois()
    return {
        'count': len(aois),
        'aois': [
            {
                'aoi_id': a.aoi_id,
                'name': a.name,
                'region': a.region,
                'basin': a.basin,
                'priority': a.priority,
                'bbox': list(a.bbox),
                'offshore_marine_bbox': list(a.offshore_marine_bbox),
                'estuarine_inland_zones': list(a.estuarine_inland_zones),
                'water_regime_notes': a.water_regime_notes,
                'intended_research_purpose': a.intended_research_purpose,
                'overlapping_aois': list(a.overlapping_aois),
                'geojson_geometry': a.geojson_geometry,
                'offshore_geojson_geometry': a.offshore_geojson_geometry,
            }
            for a in aois
        ],
    }


@router.get('/coastal-scenes/search', summary='Search CDSE STAC Sentinel-2 L2A scenes for a coastal AOI')
def search_coastal_scenes(
    aoi_id: str = Query(..., description='Coastal AOI identifier from /api/coastal-aois'),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    max_cloud_cover: float = Query(default=35.0, ge=0.0, le=100.0),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return coastal_scene_discovery_service.search_coastal_scenes(
        db,
        aoi_id=aoi_id,
        date_from=date_from,
        date_to=date_to,
        max_cloud_cover=max_cloud_cover,
        limit=limit,
        offset=offset,
    )


@router.get('/coastal-scenes/{scene_id}', summary='Get coastal scene metadata, bands, and suitability')
def get_coastal_scene(
    scene_id: str,
    aoi_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    scene = _scene_repo.get_by_id_or_identifier(db, scene_id)
    if scene is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Coastal scene '{scene_id}' not found.",
        )
    meta = scene.metadata_json or {}
    resolved_aoi_id = aoi_id or meta.get('coastal_aoi_id')
    footprint = geom_to_geojson(scene.footprint_geom) if scene.footprint_geom is not None else None
    suitability = None
    if resolved_aoi_id:
        aoi = coastal_aoi_service.get_aoi(str(resolved_aoi_id))
        suitability = evaluate_scene_suitability(
            aoi=aoi,
            footprint_geojson=footprint,
            cloud_cover_pct=scene.cloud_cover_pct,
            acquired_at_utc=scene.acquired_at_utc,
            available_bands=list(meta.get('available_bands') or []),
            date_from=scene.acquired_at_utc,
            date_to=scene.acquired_at_utc,
        )

    downloads = meta.get('downloads') or {}
    return {
        'id': str(scene.id),
        'scene_identifier': scene.scene_identifier,
        'aoi_id': resolved_aoi_id,
        'sensor': scene.sensor,
        'platform': scene.platform,
        'acquired_at_utc': scene.acquired_at_utc.isoformat(),
        'cloud_cover_pct': scene.cloud_cover_pct,
        'processing_level': scene.processing_level,
        'processing_baseline': meta.get('processing_baseline'),
        'mgrs_tile': meta.get('mgrs_tile'),
        'provider': meta.get('provider'),
        'imagery_downloaded': bool(meta.get('imagery_downloaded', False)),
        'footprint_geojson': footprint,
        'available_bands': list(meta.get('available_bands') or []),
        'band_resolutions': dict(meta.get('band_resolutions') or {}),
        'downloads': downloads,
        'suitability': suitability,
    }


@router.post('/coastal-scenes/{scene_id}/download', summary='Download required Sentinel-2 bands for a coastal scene')
def download_coastal_scene(
    scene_id: str,
    payload: CoastalSceneDownloadRequest = Body(default_factory=CoastalSceneDownloadRequest),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    scene = _scene_repo.get_by_id_or_identifier(db, scene_id)
    if scene is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Coastal scene '{scene_id}' not found.",
        )

    results: list[dict[str, Any]] = []
    for band_key in payload.bands:
        dl = raster_download_service.download_asset(db, scene_id=scene.scene_identifier, asset_key=band_key)
        results.append(
            {
                'band': dl.band,
                'asset_key': dl.asset_key,
                'status': dl.status,
                'file_size_bytes': dl.file_size_bytes,
                'sha256': dl.sha256,
            }
        )

    return {
        'scene_id': str(scene.id),
        'scene_identifier': scene.scene_identifier,
        'requested_bands': payload.bands,
        'completed_count': sum(1 for r in results if r['status'] == 'completed'),
        'results': results,
    }


@router.get('/coastal-scenes/{scene_id}/quality', summary='Get scene quality & processing summary')
def get_coastal_scene_quality(
    scene_id: str,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    scene = _scene_repo.get_by_id_or_identifier(db, scene_id)
    if scene is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Coastal scene '{scene_id}' not found.",
        )
    meta = scene.metadata_json or {}
    return {
        'scene_id': str(scene.id),
        'scene_identifier': scene.scene_identifier,
        'tile_cloud_cover_pct': scene.cloud_cover_pct,
        'aoi_id': meta.get('coastal_aoi_id'),
        'imagery_downloaded': bool(meta.get('imagery_downloaded', False)),
        'cloud_masking': meta.get('cloud_masking'),
        'water_masking': meta.get('water_masking'),
        'spectral_confounders': meta.get('spectral_confounders'),
        'floating_candidate_extraction': meta.get('floating_candidate_extraction'),
        'provenance_note': (
            'Tile-level STAC eo:cloud_cover is reported separately from post-acquisition '
            'SCL water/cloud/shadow statistics. SCL class 6 alone does not distinguish '
            'offshore marine water from estuarine/inland water without AOI marine bounds.'
        ),
    }


@router.get('/datasets', summary='List registered public marine debris datasets and label mappings')
def list_datasets() -> dict[str, Any]:
    return dataset_registry_service.list_datasets()


@router.get('/datasets/{dataset_id}', summary='Get details for a registered public marine debris dataset')
def get_dataset(dataset_id: str) -> dict[str, Any]:
    return dataset_registry_service.get_dataset(dataset_id)


@router.post('/datasets/validate', summary='Validate dataset samples, detect duplicates, and generate quality report')
def validate_dataset(payload: DatasetValidateRequest) -> dict[str, Any]:
    raw_samples = [s.model_dump() for s in payload.samples]
    prepared = validate_and_prepare_samples(raw_samples, seed=payload.seed)
    return {
        'report': prepared['report'],
        'markdown_report': render_quality_report_markdown(prepared['report']),
        'invalid_samples': prepared['invalid_samples'],
    }
