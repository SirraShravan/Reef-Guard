import type { BasinId } from './basin';

export interface SatelliteSceneItem {
  id: string;
  scene_identifier: string;
  sensor: string;
  platform: string;
  acquired_at_utc: string;
  cloud_cover_pct: number | null;
  processing_level: string;
  footprint_geojson: { type: 'Polygon'; coordinates: [number, number][][] } | null;
  provider: string;
  imagery_downloaded: boolean;
  is_synthetic: boolean;
  asset_keys: string[];
}

export type SceneAssetStatus = 'available' | 'missing' | 'invalid' | 'unsupported';
export type SceneValidationStatus = 'valid' | 'partial' | 'invalid' | 'empty';
export type AssetDownloadStatus =
  | 'not_downloaded'
  | 'pending'
  | 'downloading'
  | 'completed'
  | 'failed';

export interface SceneAssetDetail {
  band: string;
  asset_key: string | null;
  status: SceneAssetStatus;
  url: string | null;
  media_type: string | null;
  title: string | null;
  roles: string[];
  resolution_m: number | null;
  validation_message: string | null;
  download_status?: AssetDownloadStatus;
  file_size_bytes?: number | null;
  sha256?: string | null;
  downloaded_at_utc?: string | null;
  download_error?: string | null;
}

export interface AssetDownloadResponse {
  scene_id: string;
  scene_identifier: string;
  band: string;
  asset_key: string;
  status: 'pending' | 'downloading' | 'completed' | 'failed';
  file_size_bytes: number | null;
  sha256: string | null;
  downloaded_at_utc: string | null;
  provider: string;
  imagery_downloaded: boolean;
  error_message: string | null;
}

export interface SceneAssetsResponse {
  scene_id: string;
  scene_identifier: string;
  sensor: string;
  platform: string;
  collection: string;
  provider: string;
  acquired_at_utc: string;
  cloud_cover_pct: number | null;
  imagery_downloaded: boolean;
  is_synthetic: boolean;
  validation_status: SceneValidationStatus;
  available_count: number;
  missing_count: number;
  invalid_count: number;
  unsupported_count: number;
  provenance_note: string;
  assets: SceneAssetDetail[];
}

export interface SceneDiscoverPayload {
  basin_id: BasinId;
  date_from?: string;
  date_to?: string;
  max_cloud_cover?: number;
  limit?: number;
}

export interface SceneDiscoverResponse {
  basin_id: BasinId;
  provider: string;
  collection: string;
  date_from: string;
  date_to: string;
  max_cloud_cover: number;
  discovered_count: number;
  inserted_count: number;
  skipped_count: number;
  scenes: SatelliteSceneItem[];
}

export interface RasterBounds {
  left: number;
  bottom: number;
  right: number;
  top: number;
}

export interface RasterPixelResolution {
  x: number;
  y: number;
}

export interface RasterBandStatistics {
  min: number;
  max: number;
  mean: number;
  valid_pixel_count: number;
  total_pixel_count: number;
  valid_pixel_pct: number;
}

export interface RasterInspectionResponse {
  scene_id: string;
  scene_identifier: string;
  band: string;
  asset_key: string;
  validation_status: 'valid' | 'invalid';
  validation_errors: string[];
  driver: string | null;
  width: number | null;
  height: number | null;
  band_count: number | null;
  crs: string | null;
  transform: number[] | null;
  pixel_resolution: RasterPixelResolution | null;
  bounds: RasterBounds | null;
  dtype: string | null;
  nodata: number | null;
  compression: string | null;
  statistics: RasterBandStatistics | null;
  file_size_bytes: number | null;
  inspected_at_utc: string;
}

export type SpectralIndexName = 'NDVI' | 'NDWI' | 'FDI';
export type StandardFeatureId = 'FDI_STANDARD' | 'FDI_GREEN_RED_EXPERIMENTAL' | 'NDMI';
export type WaterMaskLayerName =
  | 'WATER_MASK'
  | 'FDI_STANDARD_WATER_MASKED'
  | 'NDMI_WATER_MASKED'
  | 'FDI_EXPERIMENTAL_WATER_MASKED';
export type ConfounderLayerName =
  | 'VEGETATION_LIKE_INDICATOR'
  | 'BRIGHT_SURFACE_INDICATOR'
  | 'TURBIDITY_LIKE_INDICATOR'
  | 'SPECTRAL_AMBIGUITY_INDICATOR'
  | 'SPECTRAL_QUALITY_FLAGS';
export type CloudMaskLayerName =
  | 'CLOUD_MASK'
  | 'NDVI_CLOUD_MASKED'
  | 'NDWI_CLOUD_MASKED'
  | 'FDI_CLOUD_MASKED';
export type SpectralOverlayLayerName =
  | SpectralIndexName
  | StandardFeatureId
  | WaterMaskLayerName
  | ConfounderLayerName
  | CloudMaskLayerName
  | `PRED_${string}`;

export interface ReflectanceScalingInfo {
  quantification_value: number;
  boa_add_offset: number;
  processing_baseline: string | null;
  source: string;
}

export interface SpectralIndexArtifact {
  index_name: SpectralIndexName;
  file_name: string;
  formula: string;
  scientific_note: string;
  dtype: string;
  nodata: number;
  width: number;
  height: number;
  crs: string;
  transform: number[];
  bounds: RasterBounds;
  wgs84_bounds: RasterBounds;
  pixel_resolution: RasterPixelResolution;
  statistics: RasterBandStatistics;
  file_size_bytes: number;
  preview_url: string;
}

export interface SceneIndicesResponse {
  scene_id: string;
  scene_identifier: string;
  status: 'not_processed' | 'processing' | 'completed' | 'failed';
  is_spectral_indicator_only: boolean;
  provenance_note: string;
  reflectance_scaling: ReflectanceScalingInfo | null;
  processed_at_utc: string | null;
  error_message: string | null;
  indices: SpectralIndexArtifact[];
}

export interface ActiveSpectralOverlay {
  sceneIdentifier: string;
  indexName: SpectralOverlayLayerName;
  previewUrl: string;
  wgs84Bounds: RasterBounds;
  formula: string;
  scientificNote: string;
  statistics: RasterBandStatistics | null;
}

export interface CloudMaskQualityStats {
  total_pixels: number;
  cloud_pixels: number;
  shadow_pixels: number;
  invalid_pixels: number;
  clear_pixels: number;
  water_pixels: number;
  clear_pixel_pct: number;
}

export interface CloudMaskedArtifact {
  layer_name: CloudMaskLayerName;
  file_name: string;
  dtype: string;
  nodata: number;
  width: number;
  height: number;
  crs: string;
  transform: number[];
  bounds: RasterBounds;
  wgs84_bounds: RasterBounds;
  pixel_resolution: RasterPixelResolution;
  statistics: RasterBandStatistics | null;
  file_size_bytes: number;
  preview_url: string;
}

export interface SceneCloudMaskResponse {
  scene_id: string;
  scene_identifier: string;
  status: 'not_processed' | 'processing' | 'completed' | 'failed';
  resampling_method: string;
  is_cloud_mask_only: boolean;
  provenance_note: string;
  scl_limitations_note: string;
  masked_scl_classes: number[];
  preserved_scl_classes: number[];
  quality_stats: CloudMaskQualityStats | null;
  processed_at_utc: string | null;
  error_message: string | null;
  artifacts: CloudMaskedArtifact[];
}

export type AlignmentBandName = 'B06' | 'B11' | 'SCL';

export interface AlignedRasterArtifact {
  band: AlignmentBandName;
  file_name: string;
  resampling_method: string;
  source_resolution_m: number;
  destination_resolution_m: number;
  effective_native_resolution_m: number;
  native_resolution_note: string;
  dtype: string;
  nodata: number | null;
  width: number;
  height: number;
  crs: string;
  transform: number[];
  bounds: RasterBounds;
  pixel_resolution: RasterPixelResolution;
  file_size_bytes: number;
}

export interface SceneAlignmentResponse {
  scene_id: string;
  scene_identifier: string;
  status: 'not_processed' | 'processing' | 'completed' | 'failed';
  reference_band: string;
  reference_grid_resolution_m: number;
  resampling_method: string;
  provenance_note: string;
  native_resolution_note: string;
  processed_at_utc: string | null;
  error_message: string | null;
  artifacts: AlignedRasterArtifact[];
}

export interface StandardSpectralFeatureArtifact {
  formula_id: StandardFeatureId;
  label: string;
  file_name: string;
  relative_output_path: string;
  formula: string;
  reference_doi: string | null;
  wavelength_constants_nm: Record<string, number>;
  input_bands: string[];
  native_band_resolutions_m: Record<string, number>;
  output_resolution_m: number;
  resampling_method: string;
  scientific_note: string;
  dtype: string;
  nodata: number;
  width: number;
  height: number;
  crs: string;
  transform: number[];
  bounds: RasterBounds;
  wgs84_bounds: RasterBounds;
  pixel_resolution: RasterPixelResolution;
  valid_pixel_count: number;
  invalid_pixel_count: number;
  total_pixel_count: number;
  valid_pixel_pct: number;
  min: number;
  max: number;
  mean: number;
  file_size_bytes: number;
  preview_url: string;
  processed_at_utc: string;
}

export interface SceneStandardIndicesResponse {
  scene_id: string;
  scene_identifier: string;
  status: 'not_processed' | 'processing' | 'completed' | 'failed';
  is_spectral_indicator_only: boolean;
  disclaimer: string;
  provenance_note: string;
  reflectance_scaling: ReflectanceScalingInfo | null;
  processed_at_utc: string | null;
  error_message: string | null;
  features: StandardSpectralFeatureArtifact[];
}

export interface WaterMaskedArtifact {
  layer_name: WaterMaskLayerName;
  label: string;
  file_name: string;
  relative_output_path: string;
  dtype: string;
  nodata: number;
  width: number;
  height: number;
  crs: string;
  transform: number[];
  bounds: RasterBounds;
  wgs84_bounds: RasterBounds;
  pixel_resolution: RasterPixelResolution;
  total_pixels: number;
  water_pixels: number;
  valid_water_pixels: number;
  excluded_pixels: number;
  valid_pct: number;
  min: number | null;
  max: number | null;
  mean: number | null;
  file_size_bytes: number;
  preview_url: string;
}

export interface SceneWaterMaskResponse {
  scene_id: string;
  scene_identifier: string;
  status: 'not_processed' | 'processing' | 'completed' | 'failed';
  resampling_method: string;
  valid_scl_class: number;
  is_scl_derived_water_mask: boolean;
  disclaimer: string;
  provenance_note: string;
  scl_available: boolean;
  total_pixels: number | null;
  water_pixels: number | null;
  water_pixel_pct: number | null;
  processed_at_utc: string | null;
  error_message: string | null;
  artifacts: WaterMaskedArtifact[];
}

export interface ConfounderQualityFlagCounts {
  total_pixels: number;
  valid_clear_water_pixels: number;
  invalid_or_non_water_pixels: number;
  cloud_contaminated_pixels: number;
  shadow_contaminated_pixels: number;
  ambiguous_water_pixels: number;
  insufficient_evidence_pixels: number;
}

export interface ConfounderArtifact {
  layer_name: ConfounderLayerName;
  label: string;
  file_name: string;
  relative_output_path: string;
  dtype: string;
  nodata: number;
  width: number;
  height: number;
  crs: string;
  transform: number[];
  bounds: RasterBounds;
  wgs84_bounds: RasterBounds;
  pixel_resolution: RasterPixelResolution;
  valid_pixel_count: number;
  excluded_pixel_count: number;
  total_pixel_count: number;
  valid_pct: number;
  min: number | null;
  max: number | null;
  mean: number | null;
  scientific_note: string;
  file_size_bytes: number;
  preview_url: string;
}

export interface SceneConfoundersResponse {
  scene_id: string;
  scene_identifier: string;
  algorithm_version: string;
  status: 'not_processed' | 'processing' | 'completed' | 'failed';
  is_experimental_indicator_only: boolean;
  disclaimer: string;
  provenance_note: string;
  thresholds: Record<string, number>;
  quality_flag_definitions: Record<string, string>;
  quality_summary: ConfounderQualityFlagCounts | null;
  processed_at_utc: string | null;
  error_message: string | null;
  artifacts: ConfounderArtifact[];
}

export interface CandidateExtractionRequest {
  fdi_min?: number;
  spectral_ambiguity_max?: number;
  vegetation_like_max?: number;
  bright_surface_min?: number;
  connectivity?: 4 | 8;
  min_pixel_count?: number;
}

export interface CandidateExclusionCounts {
  total_pixels: number;
  non_water_pixels: number;
  nodata_or_invalid_pixels: number;
  cloud_or_shadow_pixels: number;
  below_fdi_threshold_pixels: number;
  excluded_by_vegetation_like_pixels: number;
  excluded_by_bright_surface_pixels: number;
  excluded_by_ambiguity_pixels: number;
  candidate_pixels_before_min_size: number;
  candidate_pixels_final: number;
}

export interface CandidateGeoJsonPolygon {
  type: 'Polygon' | 'MultiPolygon';
  coordinates: number[][][] | number[][][][];
}

export interface FloatingCandidateSummary {
  candidate_id: string;
  scene_id: string;
  scene_identifier: string;
  geometry: CandidateGeoJsonPolygon;
  centroid: [number, number];
  representative_point: [number, number];
  bbox: [number, number, number, number];
  pixel_count: number;
  pixel_area_m2: number;
  estimated_area_m2: number;
  estimated_area_ha: number;
  mean_fdi_standard: number;
  max_fdi_standard: number;
  min_fdi_standard: number;
  mean_ndmi: number | null;
  mean_ndvi: number | null;
  mean_vegetation_like: number;
  mean_bright_surface: number;
  max_bright_surface: number;
  mean_turbidity_like: number;
  mean_spectral_ambiguity: number;
  quality_flag: number;
  quality_note: string;
}

export interface SceneCandidatesResponse {
  scene_id: string;
  scene_identifier: string;
  processing_version: string;
  status: string;
  is_heuristic_candidate_only: boolean;
  disclaimer: string;
  thresholds: Record<string, number>;
  exclusion_counts: CandidateExclusionCounts | null;
  candidate_count: number;
  total_matching_candidates: number;
  total_candidate_area_m2: number;
  total_candidate_area_ha: number;
  preview_url: string | null;
  geojson_url: string | null;
  processing_duration_ms: number | null;
  processed_at_utc: string | null;
  error_message: string | null;
  candidates: FloatingCandidateSummary[];
}

export interface CandidateGeoJsonFeatureCollection {
  type: 'FeatureCollection';
  is_heuristic_candidate_only: boolean;
  disclaimer: string;
  features: Array<{
    type: 'Feature';
    id: string;
    geometry: CandidateGeoJsonPolygon;
    properties: Omit<FloatingCandidateSummary, 'geometry'>;
  }>;
}
