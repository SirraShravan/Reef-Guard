import type { BasinId } from './basin';

export interface DriftParticle {
  id: string;
  detectionId: string;
  coordinates: [number, number];
  ageHours: number;
  status: 'floating' | 'stranding_risk' | 'stranded';
  isSimulated?: boolean;
}

export interface DriftSnapshot {
  forecastHour: number; // -48, -24, 0, 24, 48, 72, 96, 120
  label: string;
  particles: DriftParticle[];
  uncertaintyPolygon?: [number, number][];
}

export interface DriftSimulationRun {
  runId: string;
  detectionId: string;
  detectionUuid?: string;
  model: string;
  windageFactor: number;
  stokesDriftEnabled: boolean;
  totalParticles: number;
  horizonHours: number;
  trajectoryLine: [number, number][];
  snapshots: DriftSnapshot[];
  isSynthetic?: boolean;
  isSimulated?: boolean;
}

export interface DriftTrajectoryApiDto {
  particle_id: number;
  forecast_hour: number;
  timestamp_utc: string;
  latitude: number;
  longitude: number;
  position_geojson: { type: 'Point'; coordinates: [number, number] } | null;
  particle_status: 'floating' | 'stranding_risk' | 'stranded';
  is_simulated: boolean;
}

export interface DriftRunApiDto {
  id: string;
  run_code: string;
  detection_id: string;
  opendrift_model: string;
  windage_factor: number;
  stokes_drift_enabled: boolean;
  duration_hours: number;
  particle_count: number;
  started_at_utc: string;
  completed_at_utc: string | null;
  status: string;
  config: Record<string, unknown>;
  results_metadata: Record<string, unknown>;
  trajectory_geojson: { type: 'LineString'; coordinates: [number, number][] } | null;
  is_synthetic: boolean;
}

export interface DriftRunDetailApiDto extends DriftRunApiDto {
  trajectories: DriftTrajectoryApiDto[];
}

export interface DriftRunQueryParams {
  basin?: BasinId;
  detectionId?: string;
}

export interface CreateDriftRunPayload {
  detectionId: string;
  windageFactor: number;
  stokesDriftEnabled: boolean;
  horizonHours?: number;
  particleCount?: number;
}
