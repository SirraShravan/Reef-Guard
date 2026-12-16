export interface CoastalAOIOverlap {
  aoi_id: string;
  overlap_description: string;
}

export interface CoastalGeoJsonPolygon {
  type: 'Polygon';
  coordinates: number[][][];
}

export interface CoastalAOIItem {
  aoi_id: string;
  name: string;
  region: string;
  basin: string;
  priority: string;
  bbox: [number, number, number, number];
  offshore_marine_bbox: [number, number, number, number];
  estuarine_inland_zones: string[];
  water_regime_notes: string;
  intended_research_purpose: string;
  overlapping_aois: CoastalAOIOverlap[];
  geojson_geometry: CoastalGeoJsonPolygon;
  offshore_geojson_geometry: CoastalGeoJsonPolygon;
}

export interface CoastalAOIListResponse {
  count: number;
  aois: CoastalAOIItem[];
}

export interface CoastalSceneSuitability {
  engineering_rank_score: number;
  suitability_tier: 'recommended' | 'acceptable' | 'limited';
  is_calibrated_suitability_score: boolean;
  is_engineering_heuristic: boolean;
  has_meaningful_offshore_coverage: boolean;
  aoi_intersection_pct: number;
  offshore_intersection_pct: number;
  tile_cloud_cover_pct: number | null;
  required_bands_present: string[];
  required_bands_missing: string[];
  disclaimer: string;
}

export interface CoastalSceneItem {
  id: string | null;
  scene_identifier: string;
  aoi_id: string;
  aoi_name: string;
  sensor: string;
  platform: string;
  acquired_at_utc: string;
  cloud_cover_pct: number | null;
  processing_level: string;
  processing_baseline: string | null;
  mgrs_tile: string | null;
  product_identifier: string;
  provider: string;
  footprint_geojson: CoastalGeoJsonPolygon | null;
  available_bands: string[];
  missing_bands: string[];
  band_resolutions: Record<string, number | null>;
  downloaded_bands: string[];
  imagery_downloaded: boolean;
  suitability: CoastalSceneSuitability;
}

export interface CoastalSceneSearchResponse {
  aoi: {
    aoi_id: string;
    name: string;
    region: string;
    basin: string;
    bbox: number[];
    offshore_marine_bbox: number[];
  };
  date_from: string;
  date_to: string;
  max_cloud_cover: number;
  provider: string;
  discovered_count: number;
  inserted_count: number;
  skipped_count: number;
  limit: number;
  offset: number;
  scenes: CoastalSceneItem[];
}

export interface CoastalSceneDownloadResponse {
  scene_id: string;
  scene_identifier: string;
  requested_bands: string[];
  completed_count: number;
  results: Array<{
    band: string;
    asset_key: string;
    status: string;
    file_size_bytes: number | null;
    sha256: string | null;
  }>;
}

export interface CoastalSceneQualityResponse {
  scene_id: string;
  scene_identifier: string;
  tile_cloud_cover_pct: number | null;
  aoi_id: string | null;
  imagery_downloaded: boolean;
  cloud_masking: Record<string, unknown> | null;
  water_masking: Record<string, unknown> | null;
  spectral_confounders: Record<string, unknown> | null;
  floating_candidate_extraction: Record<string, unknown> | null;
  provenance_note: string;
}

export interface DatasetRegistryItem {
  dataset_id: string;
  name: string;
  official_source: string;
  version: string;
  license: string;
  license_verified: boolean;
  sensor: string;
  atmospheric_correction: string;
  spatial_resolution_m: number;
  bands: string[];
  classes: string[];
  annotation_format: string[];
  geographic_coverage: string;
  temporal_coverage: string;
  download_status: string;
  local_path: string | null;
  sentinel2_compatibility: string;
  known_limitations: string[];
}

export interface DatasetRegistryResponse {
  version: string;
  notes: string;
  datasets: DatasetRegistryItem[];
}
