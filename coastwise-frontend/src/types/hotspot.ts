import type { BasinId } from './basin';

export type RiskPriority = 'P1' | 'P2' | 'P3';

export type VerificationStatus =
  | 'Pending Verification'
  | 'Field Team Dispatched'
  | 'Verified Plastic'
  | 'Natural Debris';

export interface CoastalHotspot {
  id: string;
  sectorName: string;
  stateOrRegion: string;
  basin: BasinId;
  coordinates: [number, number];
  coastlineSegment: [number, number][];
  priority: RiskPriority;
  strandingProbability: number; // 0..1
  predictedArrivalWindow: string;
  peakForecastHour: number;
  estimatedLoadKgPerKm: number;
  coastlineLengthKm: number;
  sensitivityTags: string[];
  verificationStatus: VerificationStatus;
  linkedDetectionIds: string[];
  recommendedAction: string;
  isSynthetic?: boolean;
}

export interface HotspotApiDto {
  id: string;
  sector_code: string;
  sector_name: string;
  state_or_region: string;
  basin_id: BasinId;
  latitude: number;
  longitude: number;
  location_geojson: { type: 'Point'; coordinates: [number, number] } | null;
  segment_geojson: { type: 'LineString'; coordinates: [number, number][] } | null;
  estimated_beaching_probability: number;
  expected_arrival_window: string;
  peak_forecast_hour: number;
  risk_category: RiskPriority;
  priority_score: number;
  estimated_load_kg_per_km: number;
  coastline_length_km: number;
  ecological_sensitivity: string[];
  verification_status: VerificationStatus;
  linked_detection_codes: string[];
  recommended_action: string;
  is_synthetic: boolean;
  updated_at: string;
}

export interface HotspotQueryParams {
  basin?: BasinId;
  priority?: RiskPriority;
  verificationStatus?: VerificationStatus;
}

export interface UpdateHotspotStatusPayload {
  verificationStatus: VerificationStatus;
}
