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


class AlignedRasterArtifact(BaseModel):
    band: Literal['B06', 'B11', 'SCL']
    file_name: str
    resampling_method: str
    source_resolution_m: float
    destination_resolution_m: float
    effective_native_resolution_m: float
    native_resolution_note: str
    dtype: str
    nodata: float | int | None = None
    width: int
    height: int
    crs: str
    transform: list[float]
    bounds: RasterBounds
    pixel_resolution: RasterPixelResolution
    file_size_bytes: int


class SceneAlignmentResponse(BaseModel):
    scene_id: UUID
    scene_identifier: str
    status: Literal['not_processed', 'processing', 'completed', 'failed']
    reference_band: str = 'B02'
    reference_grid_resolution_m: float = 10.0
    resampling_method: str = 'bilinear'
    provenance_note: str
    native_resolution_note: str
    processed_at_utc: datetime | None = None
    error_message: str | None = None
    artifacts: list[AlignedRasterArtifact] = Field(default_factory=list)


StandardFeatureIdLiteral = Literal[
    'FDI_STANDARD',
    'FDI_GREEN_RED_EXPERIMENTAL',
    'NDMI',
]


class StandardSpectralFeatureArtifact(BaseModel):
    formula_id: StandardFeatureIdLiteral
    label: str
    file_name: str
    relative_output_path: str
    formula: str
    reference_doi: str | None = None
    wavelength_constants_nm: dict[str, float] = Field(default_factory=dict)
    input_bands: list[str] = Field(default_factory=list)
    native_band_resolutions_m: dict[str, int] = Field(default_factory=dict)
    output_resolution_m: float = 10.0
    resampling_method: str
    scientific_note: str
    dtype: str = 'float32'
    nodata: float = -9999.0
    width: int
    height: int
    crs: str
    transform: list[float]
    bounds: RasterBounds
    wgs84_bounds: RasterBounds
    pixel_resolution: RasterPixelResolution
    valid_pixel_count: int
    invalid_pixel_count: int
    total_pixel_count: int
    valid_pixel_pct: float
    min: float
    max: float
    mean: float
    file_size_bytes: int
    preview_url: str
    processed_at_utc: datetime


class SceneStandardIndicesResponse(BaseModel):
    scene_id: UUID
    scene_identifier: str
    status: Literal['not_processed', 'processing', 'completed', 'failed']
    is_spectral_indicator_only: bool = True
    disclaimer: str = (
        'Spectral indices identify reflectance patterns associated with floating materials. '
        'They cannot independently confirm plastic composition or identify individual plastic objects.'
    )
    provenance_note: str
    reflectance_scaling: ReflectanceScalingInfo | None = None
    processed_at_utc: datetime | None = None
    error_message: str | None = None
    features: list[StandardSpectralFeatureArtifact] = Field(default_factory=list)


WaterMaskLayerIdLiteral = Literal[
    'WATER_MASK',
    'FDI_STANDARD_WATER_MASKED',
    'NDMI_WATER_MASKED',
    'FDI_EXPERIMENTAL_WATER_MASKED',
]


class WaterMaskedArtifact(BaseModel):
    layer_name: WaterMaskLayerIdLiteral
    label: str
    file_name: str
    relative_output_path: str
    dtype: str
    nodata: float | int
    width: int
    height: int
    crs: str
    transform: list[float]
    bounds: RasterBounds
    wgs84_bounds: RasterBounds
    pixel_resolution: RasterPixelResolution
    total_pixels: int
    water_pixels: int
    valid_water_pixels: int
    excluded_pixels: int
    valid_pct: float
    min: float | None = None
    max: float | None = None
    mean: float | None = None
    file_size_bytes: int
    preview_url: str


class SceneWaterMaskResponse(BaseModel):
    scene_id: UUID
    scene_identifier: str
    status: Literal['not_processed', 'processing', 'completed', 'failed']
    resampling_method: str = 'nearest'
    valid_scl_class: int = 6
    is_scl_derived_water_mask: bool = True
    disclaimer: str = (
        'Water masking uses Sentinel-2 Scene Classification Layer class 6. '
        'It identifies pixels classified as water, including inland water bodies, '
        'and does not independently establish marine water or plastic presence.'
    )
    provenance_note: str
    scl_available: bool = False
    total_pixels: int | None = None
    water_pixels: int | None = None
    water_pixel_pct: float | None = None
    processed_at_utc: datetime | None = None
    error_message: str | None = None
    artifacts: list[WaterMaskedArtifact] = Field(default_factory=list)


ConfounderLayerIdLiteral = Literal[
    'VEGETATION_LIKE_INDICATOR',
    'BRIGHT_SURFACE_INDICATOR',
    'TURBIDITY_LIKE_INDICATOR',
    'SPECTRAL_AMBIGUITY_INDICATOR',
    'SPECTRAL_QUALITY_FLAGS',
]


class ConfounderQualityFlagCounts(BaseModel):
    total_pixels: int
    valid_clear_water_pixels: int
    invalid_or_non_water_pixels: int
    cloud_contaminated_pixels: int
    shadow_contaminated_pixels: int
    ambiguous_water_pixels: int
    insufficient_evidence_pixels: int


class ConfounderArtifact(BaseModel):
    layer_name: ConfounderLayerIdLiteral
    label: str
    file_name: str
    relative_output_path: str
    dtype: str
    nodata: float | int
    width: int
    height: int
    crs: str
    transform: list[float]
    bounds: RasterBounds
    wgs84_bounds: RasterBounds
    pixel_resolution: RasterPixelResolution
    valid_pixel_count: int
    excluded_pixel_count: int
    total_pixel_count: int
    valid_pct: float
    min: float | None = None
    max: float | None = None
    mean: float | None = None
    scientific_note: str
    file_size_bytes: int
    preview_url: str


class SceneConfoundersResponse(BaseModel):
    scene_id: UUID
    scene_identifier: str
    algorithm_version: str = 'confounders-v1.0-experimental'
    status: Literal['not_processed', 'processing', 'completed', 'failed']
    is_experimental_indicator_only: bool = True
    disclaimer: str = (
        'Spectral confounder indicators highlight reflectance patterns potentially associated with '
        'vegetation, bright surface features, turbidity, or spectral ambiguity. They are experimental '
        'indicators only and cannot independently confirm Sargassum, sea foam, turbidity, or plastic.'
    )
    provenance_note: str
    thresholds: dict[str, float] = Field(default_factory=dict)
    quality_flag_definitions: dict[str, str] = Field(default_factory=dict)
    quality_summary: ConfounderQualityFlagCounts | None = None
    processed_at_utc: datetime | None = None
    error_message: str | None = None
    artifacts: list[ConfounderArtifact] = Field(default_factory=list)


class CandidateExtractionRequest(BaseModel):
    fdi_min: float = Field(default=0.005, ge=-1.0, le=2.0)
    spectral_ambiguity_max: float = Field(default=0.35, ge=0.0, le=1.0)
    vegetation_like_max: float = Field(default=0.65, ge=0.0, le=1.0)
    bright_surface_min: float = Field(default=0.03, ge=0.0, le=1.0)
    connectivity: Literal[4, 8] = 8
    min_pixel_count: int = Field(default=4, ge=1, le=100000)


class CandidateExclusionCounts(BaseModel):
    total_pixels: int
    total_water_pixels: int
    eligible_pixels: int
    excluded_non_water: int
    excluded_cloud: int
    excluded_shadow: int
    excluded_invalid_nodata: int
    excluded_ambiguous: int
    excluded_insufficient_evidence: int
    excluded_threshold_mismatch: int
    total_candidate_pixels: int
    retained_candidate_pixels: int


class FloatingCandidateSummary(BaseModel):
    candidate_id: str
    scene_id: UUID
    scene_identifier: str
    geometry: dict[str, Any]
    centroid: list[float]
    representative_point: list[float]
    bbox: list[float]
    pixel_count: int
    pixel_area_m2: float
    estimated_area_m2: float
    estimated_area_ha: float
    mean_fdi_standard: float
    max_fdi_standard: float
    min_fdi_standard: float
    mean_ndmi: float
    mean_ndvi: float
    mean_vegetation_like: float
    mean_bright_surface: float
    max_bright_surface: float
    mean_turbidity_like: float
    mean_spectral_ambiguity: float
    quality_flag: int = 0
    quality_note: str


class SceneCandidatesResponse(BaseModel):
    scene_id: UUID
    scene_identifier: str
    processing_version: str = 'candidates-v1.0-heuristic'
    status: Literal['not_processed', 'processing', 'completed', 'failed']
    is_heuristic_candidate_only: bool = True
    disclaimer: str = (
        'Potential Floating Material Candidate: This region exhibits spectral characteristics '
        'selected by experimental heuristic thresholds. It is not a confirmed marine plastic detection. '
        'Similar spectral responses may occur from natural floating vegetation, seaweed, foam, '
        'turbidity, sediment and other surface conditions. Field verification and validated AI '
        'classification are required.'
    )
    thresholds: CandidateExtractionRequest = Field(default_factory=CandidateExtractionRequest)
    exclusion_counts: CandidateExclusionCounts | None = None
    candidate_count: int = 0
    total_matching_candidates: int = 0
    total_candidate_area_m2: float = 0.0
    total_candidate_area_ha: float = 0.0
    preview_url: str | None = None
    geojson_url: str | None = None
    processing_duration_ms: float | None = None
    processed_at_utc: datetime | None = None
    error_message: str | None = None
    candidates: list[FloatingCandidateSummary] = Field(default_factory=list)
