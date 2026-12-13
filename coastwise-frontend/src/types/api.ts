export interface ApiErrorDetail {
  code: string;
  message: string;
  status: number;
  details?: Record<string, unknown>;
}

export class ApiClientError extends Error {
  public readonly status: number;
  public readonly code: string;
  public readonly details?: Record<string, unknown>;

  constructor(detail: ApiErrorDetail) {
    super(detail.message);
    this.name = 'ApiClientError';
    this.status = detail.status;
    this.code = detail.code;
    this.details = detail.details;
  }
}

export interface PaginationMeta {
  total: number;
  limit: number;
  offset: number;
}

export interface PaginatedResponse<T> {
  items: T[];
  pagination: PaginationMeta;
}

export interface HealthStatusDto {
  status: string;
  database: string;
  postgis_version: string;
  timestamp_utc: string;
}

export interface DashboardSummaryDto {
  total_detections: number;
  total_basins: number;
  total_coastal_hotspots: number;
  completed_drift_runs: number;
  synthetic_detections: number;
  real_detections: number;
  latest_observation_utc: string | null;
  provenance_notice: string;
}

export interface ApiResponse<T> {
  data: T;
  timestampUtc: string;
  source: 'mock' | 'fastapi';
}

export interface GeoJsonFeature<P = Record<string, unknown>> {
  type: 'Feature';
  id?: string;
  properties: P;
  geometry:
    | { type: 'Point'; coordinates: [number, number] }
    | { type: 'LineString'; coordinates: [number, number][] }
    | { type: 'Polygon'; coordinates: [number, number][][] };
}

export interface GeoJsonFeatureCollection<P = Record<string, unknown>> {
  type: 'FeatureCollection';
  features: GeoJsonFeature<P>[];
}

export interface DataHookState<T> {
  data: T;
  isLoading: boolean;
  error: string | null;
  source: 'mock' | 'fastapi';
  refetch: () => void;
}
