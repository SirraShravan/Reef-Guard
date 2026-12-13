import { DETECTIONS, DRIFT_RUNS } from '../data/mockMarineData';
import { ApiClientError } from '../types/api';
import type { PaginatedResponse } from '../types/api';
import type {
  CreateDriftRunPayload,
  DriftParticle,
  DriftRunApiDto,
  DriftRunDetailApiDto,
  DriftRunQueryParams,
  DriftSimulationRun,
  DriftSnapshot,
} from '../types/drift';
import { apiRequest, simulateMockDelay, USE_MOCK_DATA } from './apiClient';

const mapDriftRunDetailDto = (dto: DriftRunDetailApiDto): DriftSimulationRun => {
  const byHour = new Map<number, DriftParticle[]>();
  dto.trajectories.forEach((t) => {
    const list = byHour.get(t.forecast_hour) ?? [];
    list.push({
      id: `${dto.run_code}-p-${t.particle_id}-${t.forecast_hour}`,
      detectionId: dto.detection_id,
      coordinates: t.position_geojson?.coordinates ?? [t.longitude, t.latitude],
      ageHours: t.forecast_hour,
      status: t.particle_status,
      isSimulated: t.is_simulated,
    });
    byHour.set(t.forecast_hour, list);
  });

  const snapshots: DriftSnapshot[] = Array.from(byHour.entries())
    .sort((a, b) => a[0] - b[0])
    .map(([hr, particles]) => ({
      forecastHour: hr,
      label: hr === 0 ? 'T0 (Obs)' : hr > 0 ? `T+${hr}h` : `T${hr}h`,
      particles,
    }));

  return {
    runId: dto.run_code,
    detectionId: dto.detection_id,
    detectionUuid: dto.detection_id,
    model: dto.opendrift_model,
    windageFactor: dto.windage_factor,
    stokesDriftEnabled: dto.stokes_drift_enabled,
    totalParticles: dto.particle_count,
    horizonHours: dto.duration_hours,
    trajectoryLine: dto.trajectory_geojson?.coordinates ?? [],
    snapshots,
    isSynthetic: dto.is_synthetic,
    isSimulated: true,
  };
};

export const driftService = {
  async getDriftRuns(
    params: DriftRunQueryParams = {},
    signal?: AbortSignal
  ): Promise<DriftSimulationRun[]> {
    if (USE_MOCK_DATA) {
      await simulateMockDelay(160, signal);
      return DRIFT_RUNS.filter((run) => {
        if (params.detectionId && run.detectionId !== params.detectionId) return false;
        if (params.basin) {
          const det = DETECTIONS.find((d) => d.id === run.detectionId);
          if (det && det.basin !== params.basin) return false;
        }
        return true;
      });
    }

    const res = await apiRequest<PaginatedResponse<DriftRunApiDto>>('/drift-runs', {
      query: {
        basin_id: params.basin,
        limit: 25,
        offset: 0,
      },
      signal,
    });

    const details = await Promise.all(
      res.items.map((item) =>
        apiRequest<DriftRunDetailApiDto>(
          `/drift-runs/${encodeURIComponent(item.run_code)}`,
          { signal }
        )
      )
    );
    return details.map(mapDriftRunDetailDto);
  },

  async getDriftRunById(id: string, signal?: AbortSignal): Promise<DriftSimulationRun> {
    if (USE_MOCK_DATA) {
      await simulateMockDelay(100, signal);
      const found = DRIFT_RUNS.find((r) => r.runId === id);
      if (!found) {
        throw new ApiClientError({
          status: 404,
          code: 'DRIFT_RUN_NOT_FOUND',
          message: `Drift run ${id} not found.`,
        });
      }
      return found;
    }

    const dto = await apiRequest<DriftRunDetailApiDto>(
      `/drift-runs/${encodeURIComponent(id)}`,
      { signal }
    );
    return mapDriftRunDetailDto(dto);
  },

  async createDriftRun(
    payload: CreateDriftRunPayload,
    signal?: AbortSignal
  ): Promise<DriftSimulationRun> {
    if (USE_MOCK_DATA) {
      await simulateMockDelay(260, signal);
      const base =
        DRIFT_RUNS.find((r) => r.detectionId === payload.detectionId) ?? DRIFT_RUNS[0];
      return {
        ...base,
        windageFactor: payload.windageFactor,
        stokesDriftEnabled: payload.stokesDriftEnabled,
        horizonHours: payload.horizonHours ?? base.horizonHours,
        totalParticles: payload.particleCount ?? base.totalParticles,
      };
    }

    const dto = await apiRequest<DriftRunApiDto>('/drift-runs', {
      method: 'POST',
      body: {
        detection_id: payload.detectionId,
        duration_hours: payload.horizonHours ?? 120,
        particle_count: payload.particleCount ?? 2500,
        windage_percent: Number((payload.windageFactor * 100).toFixed(2)),
        stokes_drift_enabled: payload.stokesDriftEnabled,
      },
      signal,
    });
    return {
      runId: dto.run_code,
      detectionId: dto.detection_id,
      detectionUuid: dto.detection_id,
      model: dto.opendrift_model,
      windageFactor: dto.windage_factor,
      stokesDriftEnabled: dto.stokes_drift_enabled,
      totalParticles: dto.particle_count,
      horizonHours: dto.duration_hours,
      trajectoryLine: dto.trajectory_geojson?.coordinates ?? [],
      snapshots: [],
      isSynthetic: dto.is_synthetic,
      isSimulated: true,
    };
  },
};
