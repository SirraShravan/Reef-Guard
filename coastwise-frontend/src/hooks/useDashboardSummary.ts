import { dashboardService } from '../services/dashboardService';
import type { DashboardSummaryDto, HealthStatusDto } from '../types/api';
import { useAsyncQuery } from './useAsyncQuery';

export function useBackendHealth() {
  return useAsyncQuery<HealthStatusDto | null>(
    (signal) => dashboardService.getHealth(signal),
    null,
    []
  );
}

export function useDashboardSummary() {
  return useAsyncQuery<DashboardSummaryDto | null>(
    (signal) => dashboardService.getSummary(signal),
    null,
    []
  );
}
