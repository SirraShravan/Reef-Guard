export type OperationalMode = 'surveillance' | 'drift' | 'coastal_risk';

export type BasinId = 'bay_of_bengal' | 'arabian_sea' | 'andaman_sea';

export interface BasinRegion {
  id: BasinId;
  name: string;
  center: [number, number]; // [lon, lat]
  zoom: number;
  activePass: string;
  isSynthetic?: boolean;
  metOceanSummary: {
    currentKnots: number;
    windKnots: number;
    waveHeightM: number;
    sstC: number;
  };
}

export interface BasinApiDto {
  id: BasinId;
  name: string;
  center_lon: number;
  center_lat: number;
  default_zoom: number;
  active_pass_label: string | null;
  boundary_geojson: { type: string; coordinates: unknown } | null;
  metadata_json: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface LayerVisibilityState {
  sentinel2Optical: boolean;
  sentinel1Sar: boolean;
  openDriftPlumes: boolean;
  oceanCurrents: boolean;
  windVectors: boolean;
  coastalRiskZones: boolean;
  bathymetryGrid: boolean;
}
