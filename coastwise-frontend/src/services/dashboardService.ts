import { COASTAL_HOTSPOTS, DETECTIONS, DRIFT_RUNS, BASIN_REGIONS } from '../data/mockMarineData';
import type { DashboardSummaryDto, HealthStatusDto } from '../types/api';
import { apiRequest, simulateMockDelay, USE_MOCK_DATA } from './apiClient';

export const dashboardService = {
  async getHealth(signal?: AbortSignal): Promise<HealthStatusDto> {
    if (USE_MOCK_DATA) {
      await simulateMockDelay(80, signal);
      return {
        status: 'ok',
        database: 'mock-adapter',
        postgis_version: 'N/A (Mock Mode)',
        timestamp_utc: new Date().toISOString(),
      };
    }
    return apiRequest<HealthStatusDto>('/health', { signal });
  },

  async getSummary(signal?: AbortSignal): Promise<DashboardSummaryDto> {
    if (USE_MOCK_DATA) {
      await simulateMockDelay(100, signal);
      return {
        total_detections: DETECTIONS.length,
        total_basins: BASIN_REGIONS.length,
        total_coastal_hotspots: COASTAL_HOTSPOTS.length,
        completed_drift_runs: DRIFT_RUNS.length,
        synthetic_detections: DETECTIONS.length,
        real_detections: 0,
        latest_observation_utc: DETECTIONS[0]?.acquiredAtUtc ?? null,
        provenance_notice: 'Mock data mode enabled (VITE_USE_MOCK_DATA=true).',
      };
    }
    return apiRequest<DashboardSummaryDto>('/dashboard/summary', { signal });
  },
};
