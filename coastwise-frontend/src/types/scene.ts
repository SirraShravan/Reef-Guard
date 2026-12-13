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
export type CloudMaskLayerName =
  | 'CLOUD_MASK'
  | 'NDVI_CLOUD_MASKED'
  | 'NDWI_CLOUD_MASKED'
  | 'FDI_CLOUD_MASKED';
export type SpectralOverlayLayerName = SpectralIndexName | CloudMaskLayerName;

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
