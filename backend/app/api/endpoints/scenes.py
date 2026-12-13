from datetime import datetime

from fastapi import APIRouter, Depends, Query
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.scene import (
    AssetDownloadResponse,
    RasterInspectionResponse,
    SceneAssetsResponse,
    SceneCloudMaskResponse,
    SceneDiscoverRequest,
    SceneDiscoverResponse,
    SceneIndicesResponse,
    SceneListResponse,
)
from app.services.cloud_masking import cloud_masking_service
from app.services.raster_downloader import raster_download_service
from app.services.raster_inspection import raster_inspection_service
from app.services.satellite_ingestion import satellite_ingestion_service
from app.services.spectral_processing import spectral_processing_service

router = APIRouter(prefix='/scenes', tags=['Satellite Scenes'])


@router.get(
    '',
    response_model=SceneListResponse,
    summary='List ingested Sentinel satellite scene metadata',
)
def list_scenes(
    basin_id: str | None = Query(default=None, description='Filter by PostGIS basin intersection'),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    max_cloud_cover: float | None = Query(default=None, ge=0.0, le=100.0),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> SceneListResponse:
    return satellite_ingestion_service.list_scenes(
        db,
        basin_id=basin_id,
        date_from=date_from,
        date_to=date_to,
        max_cloud_cover=max_cloud_cover,
        limit=limit,
        offset=offset,
    )


@router.post(
    '/discover',
    response_model=SceneDiscoverResponse,
    summary='Discover Sentinel-2 L2A scenes from Copernicus Data Space STAC and store metadata',
)
def discover_scenes(
    payload: SceneDiscoverRequest,
    db: Session = Depends(get_db),
) -> SceneDiscoverResponse:
    return satellite_ingestion_service.discover_and_ingest(db, payload)


@router.get(
    '/{scene_id}/assets',
    response_model=SceneAssetsResponse,
    summary='Inspect and validate Sentinel-2 L2A STAC asset metadata for a scene',
)
def get_scene_assets(
    scene_id: str,
    db: Session = Depends(get_db),
) -> SceneAssetsResponse:
    return satellite_ingestion_service.inspect_scene_assets(db, scene_id)


@router.post(
    '/{scene_id}/assets/{asset_key}/download',
    response_model=AssetDownloadResponse,
    summary='Download and validate a Sentinel-2 L2A raster band (B02, B03, B04, B08)',
)
def download_scene_asset(
    scene_id: str,
    asset_key: str,
    db: Session = Depends(get_db),
) -> AssetDownloadResponse:
    return raster_download_service.download_asset(db, scene_id=scene_id, asset_key=asset_key)


@router.get(
    '/{scene_id}/assets/{asset_key}/inspect',
    response_model=RasterInspectionResponse,
    summary='Inspect downloaded Sentinel-2 raster file and extract geospatial metadata',
)
def inspect_scene_asset(
    scene_id: str,
    asset_key: str,
    db: Session = Depends(get_db),
) -> RasterInspectionResponse:
    return raster_inspection_service.inspect_scene_asset(
        db, scene_id=scene_id, asset_key=asset_key
    )


@router.post(
    '/{scene_id}/process-indices',
    response_model=SceneIndicesResponse,
    summary='Compute georeferenced NDVI, NDWI, and FDI Float32 rasters for a downloaded Sentinel-2 scene',
)
def process_scene_indices(
    scene_id: str,
    db: Session = Depends(get_db),
) -> SceneIndicesResponse:
    return spectral_processing_service.process_scene_indices(db, scene_id)


@router.get(
    '/{scene_id}/indices',
    response_model=SceneIndicesResponse,
    summary='Get spectral index processing status and derived GeoTIFF metadata',
)
def get_scene_indices(
    scene_id: str,
    db: Session = Depends(get_db),
) -> SceneIndicesResponse:
    return spectral_processing_service.get_scene_indices(db, scene_id)


@router.get(
    '/{scene_id}/indices/{index_name}/preview.png',
    summary='Serve colorized WGS84-aligned PNG preview for MapLibre spectral index overlay',
)
def get_scene_index_preview(
    scene_id: str,
    index_name: str,
    db: Session = Depends(get_db),
) -> FileResponse:
    preview_path = spectral_processing_service.get_index_preview_path(
        db, scene_id=scene_id, index_name=index_name
    )
    return FileResponse(preview_path, media_type='image/png')


@router.post(
    '/{scene_id}/process-cloud-mask',
    response_model=SceneCloudMaskResponse,
    summary='Apply Sentinel-2 SCL cloud, shadow, and invalid-pixel masking to spectral indices',
)
def process_scene_cloud_mask(
    scene_id: str,
    db: Session = Depends(get_db),
) -> SceneCloudMaskResponse:
    return cloud_masking_service.process_cloud_mask(db, scene_id)


@router.get(
    '/{scene_id}/cloud-mask',
    response_model=SceneCloudMaskResponse,
    summary='Get SCL cloud-masking status, quality statistics, and masked layer metadata',
)
def get_scene_cloud_mask(
    scene_id: str,
    db: Session = Depends(get_db),
) -> SceneCloudMaskResponse:
    return cloud_masking_service.get_cloud_mask(db, scene_id)


@router.get(
    '/{scene_id}/cloud-mask/{layer_name}/preview.png',
    summary='Serve colorized WGS84-aligned PNG preview for cloud-mask or masked index overlay',
)
def get_scene_cloud_mask_preview(
    scene_id: str,
    layer_name: str,
    db: Session = Depends(get_db),
) -> FileResponse:
    preview_path = cloud_masking_service.get_cloud_mask_preview_path(
        db, scene_id=scene_id, layer_name=layer_name
    )
    return FileResponse(preview_path, media_type='image/png')
