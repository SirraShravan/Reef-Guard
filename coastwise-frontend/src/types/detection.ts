import type { BasinId } from './basin';

export type DebrisClass = 'plastic' | 'seaweed' | 'foam' | 'wave_glint';

export type SensorSource = 'Sentinel-2 MSI' | 'Sentinel-1 SAR' | 'Multi-Sensor Fusion';

export interface SpectralBandPoint {
  band: string;
  wavelengthNm: number;
  observed: number;
  plasticRef: number;
  seaweedRef: number;
}

export interface DetectionFeature {
  id: string;
  name: string;
  basin: BasinId;
  coordinates: [number, number]; // [lon, lat]
  polygon: [number, number][]; // closed ring
  classification: DebrisClass;
  confidence: number; // 0..1
  classProbabilities: Record<DebrisClass, number>;
  areaM2: number;
  estimatedMassKg: number;
  sensor: SensorSource;
  acquiredAtUtc: string;
  indices: {
    fdi: number; // Floating Debris Index
    ndvi: number;
    ndwi: number;
    sarVvDb: number;
    sarVhDb: number;
  };
  spectralProfile: SpectralBandPoint[];
  metOcean: {
    currentSpeedMs: number;
    currentDirDeg: number;
    windSpeedMs: number;
    windDirDeg: number;
    waveHeightM: number;
    sstC: number;
  };
  linkedHotspotId?: string;
  uuid?: string;
  isSynthetic?: boolean;
  provenanceNote?: string;
}

export interface SpectralBandApiDto {
  band_name: string;
  wavelength_nm: number | null;
  observed_value: number;
  plastic_ref_value: number | null;
  seaweed_ref_value: number | null;
  unit: string;
  fdi: number | null;
  ndvi: number | null;
  ndwi: number | null;
}

export interface DetectionApiDto {
  id: string;
  external_code: string;
  name: string;
  basin_id: BasinId;
  model_version_id: string;
  detected_at_utc: string;
  latitude: number;
  longitude: number;
  location_geojson: { type: 'Point'; coordinates: [number, number] } | null;
  boundary_geojson: { type: 'Polygon'; coordinates: [number, number][][] } | null;
  detection_class: DebrisClass;
  confidence_score: number;
  class_probabilities: Record<string, number>;
  estimated_area_m2: number;
  estimated_mass_kg: number;
  satellite_source: SensorSource;
  processing_status: string;
  is_synthetic: boolean;
  provenance: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface DetectionDetailApiDto extends DetectionApiDto {
  spectral_measurements: SpectralBandApiDto[];
}

export interface DetectionQueryParams {
  basin?: BasinId;
  classes?: DebrisClass[];
  minConfidence?: number;
  sensor?: SensorSource;
}

export interface SpectralProfileResponse {
  detectionId: string;
  sensor: SensorSource;
  indices: DetectionFeature['indices'];
  spectralProfile: SpectralBandPoint[];
}
