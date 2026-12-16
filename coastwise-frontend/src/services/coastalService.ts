import { apiRequest, USE_MOCK_DATA } from './apiClient';
import type {
  CoastalAOIListResponse,
  CoastalSceneDownloadResponse,
  CoastalSceneQualityResponse,
  CoastalSceneSearchResponse,
  DatasetRegistryResponse,
} from '../types/coastal';

export const coastalService = {
  async listAois(signal?: AbortSignal): Promise<CoastalAOIListResponse> {
    if (USE_MOCK_DATA) {
      return { count: 0, aois: [] };
    }
    return apiRequest<CoastalAOIListResponse>('/coastal-aois', { signal });
  },

  async searchCoastalScenes(
    params: {
      aoi_id: string;
      date_from?: string;
      date_to?: string;
      max_cloud_cover?: number;
      limit?: number;
      offset?: number;
    },
    signal?: AbortSignal
  ): Promise<CoastalSceneSearchResponse> {
    if (USE_MOCK_DATA) {
      throw new Error('Coastal CDSE STAC search requires live backend API mode.');
    }
    const qs = new URLSearchParams();
    qs.set('aoi_id', params.aoi_id);
    if (params.date_from) qs.set('date_from', params.date_from);
    if (params.date_to) qs.set('date_to', params.date_to);
    if (params.max_cloud_cover !== undefined) {
      qs.set('max_cloud_cover', String(params.max_cloud_cover));
    }
    if (params.limit !== undefined) qs.set('limit', String(params.limit));
    if (params.offset !== undefined) qs.set('offset', String(params.offset));
    return apiRequest<CoastalSceneSearchResponse>(`/coastal-scenes/search?${qs.toString()}`, {
      signal,
    });
  },

  async downloadCoastalScene(
    sceneId: string,
    bands?: string[],
    signal?: AbortSignal
  ): Promise<CoastalSceneDownloadResponse> {
    if (USE_MOCK_DATA) {
      throw new Error('Coastal scene download requires live backend API mode.');
    }
    return apiRequest<CoastalSceneDownloadResponse>(
      `/coastal-scenes/${encodeURIComponent(sceneId)}/download`,
      {
        method: 'POST',
        body: bands ? { bands } : {},
        signal,
      }
    );
  },

  async getCoastalSceneQuality(
    sceneId: string,
    signal?: AbortSignal
  ): Promise<CoastalSceneQualityResponse> {
    if (USE_MOCK_DATA) {
      throw new Error('Coastal scene quality inspection requires live backend API mode.');
    }
    return apiRequest<CoastalSceneQualityResponse>(
      `/coastal-scenes/${encodeURIComponent(sceneId)}/quality`,
      { signal }
    );
  },

  async listDatasets(signal?: AbortSignal): Promise<DatasetRegistryResponse> {
    if (USE_MOCK_DATA) {
      return { version: '1.0.0', notes: 'Mock mode', datasets: [] };
    }
    return apiRequest<DatasetRegistryResponse>('/datasets', { signal });
  },
};
