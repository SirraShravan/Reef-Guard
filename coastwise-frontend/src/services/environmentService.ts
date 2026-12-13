import { CURRENT_VECTORS } from '../data/mockMarineData';
import type { PaginatedResponse } from '../types/api';
import type {
  CurrentVectorPoint,
  EnvironmentObservationApiDto,
  MetoceanQueryParams,
} from '../types/metocean';
import { apiRequest, simulateMockDelay, USE_MOCK_DATA } from './apiClient';

const mapEnvironmentDto = (dto: EnvironmentObservationApiDto): CurrentVectorPoint => ({
  id: dto.id,
  coordinates: dto.location_geojson?.coordinates ?? [dto.longitude, dto.latitude],
  speedMs: dto.current_speed_ms,
  directionDeg: dto.current_direction_deg,
  windSpeedMs: dto.wind_speed_ms,
  windDirDeg: dto.wind_direction_deg,
  source: dto.source_provider,
  waveHeightM: dto.wave_height_m,
  stokesDriftMs: dto.stokes_drift_ms,
  sstC: dto.sst_c,
  isSynthetic: dto.is_synthetic,
});

export const environmentService = {
  async getObservations(
    params: MetoceanQueryParams = {},
    signal?: AbortSignal
  ): Promise<CurrentVectorPoint[]> {
    if (USE_MOCK_DATA) {
      await simulateMockDelay(130, signal);
      return CURRENT_VECTORS;
    }

    const res = await apiRequest<PaginatedResponse<EnvironmentObservationApiDto>>(
      '/environment',
      {
        query: {
          basin_id: params.basin,
          limit: 100,
          offset: 0,
        },
        signal,
      }
    );
    return res.items.map(mapEnvironmentDto);
  },
};
