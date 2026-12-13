import type { BasinId } from './basin';

export interface CurrentVectorPoint {
  id: string;
  coordinates: [number, number];
  speedMs: number;
  directionDeg: number;
  windSpeedMs: number;
  windDirDeg: number;
  source: 'Copernicus Marine' | 'INCOIS' | 'ERA5';
  waveHeightM?: number | null;
  stokesDriftMs?: number | null;
  sstC?: number | null;
  isSynthetic?: boolean;
}

export interface EnvironmentObservationApiDto {
  id: string;
  basin_id: BasinId;
  observed_at_utc: string;
  latitude: number;
  longitude: number;
  location_geojson: { type: 'Point'; coordinates: [number, number] } | null;
  current_speed_ms: number;
  current_speed_unit: string;
  current_direction_deg: number;
  wind_speed_ms: number;
  wind_speed_unit: string;
  wind_direction_deg: number;
  wave_height_m: number | null;
  wave_height_unit: string;
  stokes_drift_ms: number | null;
  stokes_drift_unit: string;
  sst_c: number | null;
  sst_unit: string;
  source_provider: 'Copernicus Marine' | 'INCOIS' | 'ERA5';
  quality_flag: string;
  quality_metadata: Record<string, unknown>;
  is_synthetic: boolean;
}

export interface MetoceanQueryParams {
  basin?: BasinId;
  timestampUtc?: string;
}
