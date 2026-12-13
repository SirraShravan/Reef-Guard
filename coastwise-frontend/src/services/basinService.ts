import { BASIN_REGIONS } from '../data/mockMarineData';
import type { BasinApiDto, BasinRegion } from '../types/basin';
import { apiRequest, simulateMockDelay, USE_MOCK_DATA } from './apiClient';

const mapBasinDto = (dto: BasinApiDto): BasinRegion => {
  const fallback = BASIN_REGIONS.find((b) => b.id === dto.id);
  return {
    id: dto.id,
    name: dto.name,
    center: [dto.center_lon, dto.center_lat],
    zoom: dto.default_zoom,
    activePass: dto.active_pass_label ?? 'No active pass',
    isSynthetic: Boolean(dto.metadata_json?.is_synthetic_demo),
    metOceanSummary: fallback?.metOceanSummary ?? {
      currentKnots: 0,
      windKnots: 0,
      waveHeightM: 0,
      sstC: 0,
    },
  };
};

export const basinService = {
  async getBasins(signal?: AbortSignal): Promise<BasinRegion[]> {
    if (USE_MOCK_DATA) {
      await simulateMockDelay(120, signal);
      return BASIN_REGIONS;
    }
    const dtos = await apiRequest<BasinApiDto[]>('/basins', { signal });
    return dtos.map(mapBasinDto);
  },
};
