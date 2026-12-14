from datetime import datetime

from fastapi import APIRouter, Depends, Query
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.scene import (
    AssetDownloadResponse,
    RasterInspectionResponse,
    SceneAlignmentResponse,
    SceneAssetsResponse,
    SceneCloudMaskResponse,
    SceneConfoundersResponse,
    SceneDiscoverRequest,
    SceneDiscoverResponse,
    SceneIndicesResponse,
    SceneListResponse,
    SceneStandardIndicesResponse,
    SceneWaterMaskResponse,
)
from app.services.cloud_masking import cloud_masking_service
from app.services.raster_alignment import raster_alignment_service
from app.services.raster_downloader import raster_download_service
from app.services.raster_inspection import raster_inspection_service
from app.services.satellite_ingestion import satellite_ingestion_service
from app.services.spectral_processing import spectral_processing_service
from app.services.spectral_confounder_analysis import spectral_confounder_service
from app.services.standard_spectral_processing import standard_spectral_service
from app.services.water_masking import water_masking_service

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
    summary='Download and validate a Sentinel-2 L2A raster band (B02, B03, B04, B06, B08, B11, SCL)',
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


@router.post(
    '/{scene_id}/process-alignment',
    response_model=SceneAlignmentResponse,
    summary='Align native 20m B06/B11 reflectance onto the scene B02 10m grid',
)
def process_scene_alignment(
    scene_id: str,
    db: Session = Depends(get_db),
) -> SceneAlignmentResponse:
    return raster_alignment_service.process_alignment(db, scene_id)


@router.get(
    '/{scene_id}/alignment',
    response_model=SceneAlignmentResponse,
    summary='Get B06/B11 10m-grid alignment status and GeoTIFF metadata',
)
def get_scene_alignment(
    scene_id: str,
    db: Session = Depends(get_db),
) -> SceneAlignmentResponse:
    return raster_alignment_service.get_alignment(db, scene_id)


@router.post(
    '/{scene_id}/process-standard-indices',
    response_model=SceneStandardIndicesResponse,
    summary='Compute Biermann et al. (2020) corrected Standard FDI and NDMI on 10m grid',
)
def process_scene_standard_indices(
    scene_id: str,
    db: Session = Depends(get_db),
) -> SceneStandardIndicesResponse:
    return standard_spectral_service.process_standard_indices(db, scene_id)


@router.get(
    '/{scene_id}/standard-indices',
    response_model=SceneStandardIndicesResponse,
    summary='Get Standard FDI, NDMI, and Experimental Green-Red FDI status and metadata',
)
def get_scene_standard_indices(
    scene_id: str,
    db: Session = Depends(get_db),
) -> SceneStandardIndicesResponse:
    return standard_spectral_service.get_standard_indices(db, scene_id)


@router.get(
    '/{scene_id}/standard-indices/{feature_id}/preview.png',
    summary='Serve colorized WGS84-aligned PNG preview for Standard FDI, NDMI, or Experimental FDI',
)
def get_scene_standard_preview(
    scene_id: str,
    feature_id: str,
    db: Session = Depends(get_db),
) -> FileResponse:
    preview_path = standard_spectral_service.get_standard_preview_path(
        db, scene_id=scene_id, feature_id=feature_id
    )
    return FileResponse(preview_path, media_type='image/png')


@router.post(
    '/{scene_id}/process-water-mask',
    response_model=SceneWaterMaskResponse,
    summary='Generate strict SCL class-6 water mask and water-masked spectral products',
)
def process_scene_water_mask(
    scene_id: str,
    db: Session = Depends(get_db),
) -> SceneWaterMaskResponse:
    return water_masking_service.process_water_mask(db, scene_id)


@router.get(
    '/{scene_id}/water-mask',
    response_model=SceneWaterMaskResponse,
    summary='Get SCL class-6 water mask status, statistics, and water-masked layer metadata',
)
def get_scene_water_mask(
    scene_id: str,
    db: Session = Depends(get_db),
) -> SceneWaterMaskResponse:
    return water_masking_service.get_water_mask(db, scene_id)


@router.get(
    '/{scene_id}/water-mask/{layer_name}/preview.png',
    summary='Serve transparent WGS84-aligned PNG preview for water-masked spectral products',
)
def get_scene_water_mask_preview(
    scene_id: str,
    layer_name: str,
    db: Session = Depends(get_db),
) -> FileResponse:
    preview_path = water_masking_service.get_water_mask_preview_path(
        db, scene_id=scene_id, layer_name=layer_name
    )
    return FileResponse(preview_path, media_type='image/png')


@router.post(
    '/{scene_id}/process-confounders',
    response_model=SceneConfoundersResponse,
    summary='Run experimental spectral confounder analysis on water-masked Sentinel-2 imagery',
)
def process_scene_confounders(
    scene_id: str,
    db: Session = Depends(get_db),
) -> SceneConfoundersResponse:
    return spectral_confounder_service.process_confounders(db, scene_id)


@router.get(
    '/{scene_id}/confounders',
    response_model=SceneConfoundersResponse,
    summary='Get spectral confounder analysis status, thresholds, and quality flag summary',
)
def get_scene_confounders(
    scene_id: str,
    db: Session = Depends(get_db),
) -> SceneConfoundersResponse:
    return spectral_confounder_service.get_confounders(db, scene_id)


@router.get(
    '/{scene_id}/confounders/{layer_name}/preview.png',
    summary='Serve transparent WGS84-aligned PNG preview for spectral confounder indicators',
)
def get_scene_confounder_preview(
    scene_id: str,
    layer_name: str,
    db: Session = Depends(get_db),
) -> FileResponse:
    preview_path = spectral_confounder_service.get_confounder_preview_path(
        db, scene_id=scene_id, layer_name=layer_name
    )
    return FileResponse(preview_path, media_type='image/png')
