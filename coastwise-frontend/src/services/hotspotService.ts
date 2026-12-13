import { COASTAL_HOTSPOTS } from '../data/mockMarineData';
import { ApiClientError } from '../types/api';
import type { PaginatedResponse } from '../types/api';
import type {
  CoastalHotspot,
  HotspotApiDto,
  HotspotQueryParams,
  UpdateHotspotStatusPayload,
} from '../types/hotspot';
import { apiRequest, simulateMockDelay, USE_MOCK_DATA } from './apiClient';

const mapHotspotDto = (dto: HotspotApiDto): CoastalHotspot => ({
  id: dto.sector_code,
  sectorName: dto.sector_name,
  stateOrRegion: dto.state_or_region,
  basin: dto.basin_id,
  coordinates: dto.location_geojson?.coordinates ?? [dto.longitude, dto.latitude],
  coastlineSegment: dto.segment_geojson?.coordinates ?? [[dto.longitude, dto.latitude]],
  priority: dto.risk_category,
  strandingProbability: dto.estimated_beaching_probability,
  predictedArrivalWindow: dto.expected_arrival_window,
  peakForecastHour: dto.peak_forecast_hour,
  estimatedLoadKgPerKm: dto.estimated_load_kg_per_km,
  coastlineLengthKm: dto.coastline_length_km,
  sensitivityTags: dto.ecological_sensitivity,
  verificationStatus: dto.verification_status,
  linkedDetectionIds: dto.linked_detection_codes,
  recommendedAction: dto.recommended_action,
  isSynthetic: dto.is_synthetic,
});

export const hotspotService = {
  async getHotspots(
    params: HotspotQueryParams = {},
    signal?: AbortSignal
  ): Promise<CoastalHotspot[]> {
    if (USE_MOCK_DATA) {
      await simulateMockDelay(150, signal);
      return COASTAL_HOTSPOTS.filter((hs) => {
        if (params.basin && hs.basin !== params.basin) return false;
        if (params.priority && hs.priority !== params.priority) return false;
        if (params.verificationStatus && hs.verificationStatus !== params.verificationStatus) {
          return false;
        }
        return true;
      });
    }

    const res = await apiRequest<PaginatedResponse<HotspotApiDto>>('/hotspots', {
      query: {
        basin_id: params.basin,
        risk_category: params.priority,
        verification_status: params.verificationStatus,
        limit: 100,
        offset: 0,
      },
      signal,
    });
    return res.items.map(mapHotspotDto);
  },

  async updateHotspotStatus(
    id: string,
    payload: UpdateHotspotStatusPayload,
    signal?: AbortSignal
  ): Promise<CoastalHotspot> {
    if (USE_MOCK_DATA) {
      await simulateMockDelay(120, signal);
      const found = COASTAL_HOTSPOTS.find((h) => h.id === id);
      if (!found) {
        throw new ApiClientError({
          status: 404,
          code: 'HOTSPOT_NOT_FOUND',
          message: `Hotspot ${id} not found.`,
        });
      }
      return { ...found, verificationStatus: payload.verificationStatus };
    }

    const dto = await apiRequest<HotspotApiDto>(
      `/hotspots/${encodeURIComponent(id)}/status`,
      {
        method: 'PATCH',
        body: {
          verification_status: payload.verificationStatus,
          changed_by: 'frontend_operator',
        },
        signal,
      }
    );
    return mapHotspotDto(dto);
  },
};
