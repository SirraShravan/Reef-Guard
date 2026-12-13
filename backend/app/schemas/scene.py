from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.common import GeoJsonGeometry, PaginationMeta

AssetStatusLiteral = Literal['available', 'missing', 'invalid', 'unsupported']
SceneValidationLiteral = Literal['valid', 'partial', 'invalid', 'empty']
DownloadStatusLiteral = Literal['not_downloaded', 'pending', 'downloading', 'completed', 'failed']


class SceneAssetDetail(BaseModel):
    band: str
    asset_key: str | None = None
    status: AssetStatusLiteral
    url: str | None = None
    media_type: str | None = None
    title: str | None = None
    roles: list[str] = Field(default_factory=list)
    resolution_m: int | None = None
    validation_message: str | None = None
    download_status: DownloadStatusLiteral = 'not_downloaded'
    file_size_bytes: int | None = None
    sha256: str | None = None
    downloaded_at_utc: datetime | None = None
    download_error: str | None = None


class AssetDownloadResponse(BaseModel):
    scene_id: UUID
    scene_identifier: str
    band: str
    asset_key: str
    status: Literal['pending', 'downloading', 'completed', 'failed']
    file_size_bytes: int | None = None
    sha256: str | None = None
    downloaded_at_utc: datetime | None = None
    provider: str
    imagery_downloaded: bool
    error_message: str | None = None


class SceneAssetsResponse(BaseModel):
    scene_id: UUID
    scene_identifier: str
    sensor: str
    platform: str
    collection: str
    provider: str
    acquired_at_utc: datetime
    cloud_cover_pct: float | None
    imagery_downloaded: bool
    is_synthetic: bool
    validation_status: SceneValidationLiteral
    available_count: int
    missing_count: int
    invalid_count: int
    unsupported_count: int
    provenance_note: str
    assets: list[SceneAssetDetail]


class SatelliteSceneResponse(BaseModel):
    id: UUID
    scene_identifier: str
    sensor: str
    platform: str
    acquired_at_utc: datetime
    cloud_cover_pct: float | None
    processing_level: str
    footprint_geojson: GeoJsonGeometry | None
    provider: str
    imagery_downloaded: bool
    is_synthetic: bool
    asset_keys: list[str] = Field(default_factory=list)
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class SceneListResponse(BaseModel):
    items: list[SatelliteSceneResponse]
    pagination: PaginationMeta


class SceneDiscoverRequest(BaseModel):
    basin_id: str = Field(min_length=1, max_length=64)
    date_from: datetime | None = None
    date_to: datetime | None = None
    max_cloud_cover: float = Field(default=30.0, ge=0.0, le=100.0)
    limit: int = Field(default=15, ge=1, le=50)


class SceneDiscoverResponse(BaseModel):
    basin_id: str
    provider: str
    collection: str
    date_from: datetime
    date_to: datetime
    max_cloud_cover: float
    discovered_count: int
    inserted_count: int
    skipped_count: int
    scenes: list[SatelliteSceneResponse]


class RasterBounds(BaseModel):
    left: float
    bottom: float
    right: float
    top: float


class RasterPixelResolution(BaseModel):
    x: float
    y: float


class RasterBandStatistics(BaseModel):
    min: float
    max: float
    mean: float
    valid_pixel_count: int
    total_pixel_count: int
    valid_pixel_pct: float


class RasterInspectionResponse(BaseModel):
    scene_id: UUID
    scene_identifier: str
    band: str
    asset_key: str
    validation_status: Literal['valid', 'invalid']
    validation_errors: list[str] = Field(default_factory=list)
    driver: str | None = None
    width: int | None = None
    height: int | None = None
    band_count: int | None = None
    crs: str | None = None
    transform: list[float] | None = None
    pixel_resolution: RasterPixelResolution | None = None
    bounds: RasterBounds | None = None
    dtype: str | None = None
    nodata: float | int | None = None
    compression: str | None = None
    statistics: RasterBandStatistics | None = None
    file_size_bytes: int | None = None
    inspected_at_utc: datetime


class ReflectanceScalingInfo(BaseModel):
    quantification_value: float
    boa_add_offset: float
    processing_baseline: str | None = None
    source: str


class SpectralIndexArtifact(BaseModel):
    index_name: Literal['NDVI', 'NDWI', 'FDI']
    file_name: str
    formula: str
    scientific_note: str
    dtype: str
    nodata: float
    width: int
    height: int
    crs: str
    transform: list[float]
    bounds: RasterBounds
    wgs84_bounds: RasterBounds
    pixel_resolution: RasterPixelResolution
    statistics: RasterBandStatistics
    file_size_bytes: int
    preview_url: str


class SceneIndicesResponse(BaseModel):
    scene_id: UUID
    scene_identifier: str
    status: Literal['not_processed', 'processing', 'completed', 'failed']
    is_spectral_indicator_only: bool = True
    provenance_note: str
    reflectance_scaling: ReflectanceScalingInfo | None = None
    processed_at_utc: datetime | None = None
    error_message: str | None = None
    indices: list[SpectralIndexArtifact] = Field(default_factory=list)


class CloudMaskQualityStats(BaseModel):
    total_pixels: int
    cloud_pixels: int
    shadow_pixels: int
    invalid_pixels: int
    clear_pixels: int
    water_pixels: int
    clear_pixel_pct: float


class CloudMaskedArtifact(BaseModel):
    layer_name: Literal[
        'CLOUD_MASK',
        'NDVI_CLOUD_MASKED',
        'NDWI_CLOUD_MASKED',
        'FDI_CLOUD_MASKED',
    ]
    file_name: str
    dtype: str
    nodata: float | int
    width: int
    height: int
    crs: str
    transform: list[float]
    bounds: RasterBounds
    wgs84_bounds: RasterBounds
    pixel_resolution: RasterPixelResolution
    statistics: RasterBandStatistics | None = None
    file_size_bytes: int
    preview_url: str


class SceneCloudMaskResponse(BaseModel):
    scene_id: UUID
    scene_identifier: str
    status: Literal['not_processed', 'processing', 'completed', 'failed']
    resampling_method: str = 'nearest'
    is_cloud_mask_only: bool = True
    provenance_note: str
    scl_limitations_note: str
    masked_scl_classes: list[int] = Field(default_factory=lambda: [0, 1, 3, 8, 9, 10, 11])
    preserved_scl_classes: list[int] = Field(default_factory=lambda: [2, 4, 5, 6, 7])
    quality_stats: CloudMaskQualityStats | None = None
    processed_at_utc: datetime | None = None
    error_message: str | None = None
    artifacts: list[CloudMaskedArtifact] = Field(default_factory=list)
