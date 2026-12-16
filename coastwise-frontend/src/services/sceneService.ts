import type { PaginatedResponse } from '../types/api';
import type { BasinId } from '../types/basin';
import type {
  AssetDownloadResponse,
  RasterInspectionResponse,
  SatelliteSceneItem,
  SceneAlignmentResponse,
  SceneAssetsResponse,
  SceneCloudMaskResponse,
  SceneConfoundersResponse,
  SceneDiscoverPayload,
  SceneDiscoverResponse,
  SceneIndicesResponse,
  SceneStandardIndicesResponse,
  SceneWaterMaskResponse,
} from '../types/scene';
import { ApiClientError } from '../types/api';
import { apiRequest, simulateMockDelay, USE_MOCK_DATA } from './apiClient';

export const sceneService = {
  async getScenes(
    params: { basinId?: BasinId; maxCloudCover?: number; limit?: number } = {},
    signal?: AbortSignal
  ): Promise<SatelliteSceneItem[]> {
    if (USE_MOCK_DATA) {
      await simulateMockDelay(120, signal);
      return [];
    }

    const res = await apiRequest<PaginatedResponse<SatelliteSceneItem>>('/scenes', {
      query: {
        basin_id: params.basinId,
        max_cloud_cover: params.maxCloudCover,
        limit: params.limit ?? 30,
        offset: 0,
      },
      signal,
    });
    return res.items;
  },

  async discoverScenes(
    payload: SceneDiscoverPayload,
    signal?: AbortSignal
  ): Promise<SceneDiscoverResponse> {
    if (USE_MOCK_DATA) {
      await simulateMockDelay(200, signal);
      return {
        basin_id: payload.basin_id,
        provider: 'Mock Mode (CDSE Disabled)',
        collection: 'sentinel-2-l2a',
        date_from: new Date().toISOString(),
        date_to: new Date().toISOString(),
        max_cloud_cover: payload.max_cloud_cover ?? 30,
        discovered_count: 0,
        inserted_count: 0,
        skipped_count: 0,
        scenes: [],
      };
    }

    return apiRequest<SceneDiscoverResponse>('/scenes/discover', {
      method: 'POST',
      body: payload,
      signal,
      timeoutMs: 25000,
    });
  },

  async getSceneAssets(
    sceneId: string,
    signal?: AbortSignal
  ): Promise<SceneAssetsResponse> {
    if (USE_MOCK_DATA) {
      await simulateMockDelay(100, signal);
      throw new ApiClientError({
        status: 404,
        code: 'MOCK_MODE_NO_SCENE_ASSETS',
        message: 'Scene asset inspection requires FastAPI backend (VITE_USE_MOCK_DATA=false).',
      });
    }

    return apiRequest<SceneAssetsResponse>(
      `/scenes/${encodeURIComponent(sceneId)}/assets`,
      { signal }
    );
  },

  async downloadAsset(
    sceneId: string,
    assetKey: string,
    signal?: AbortSignal
  ): Promise<AssetDownloadResponse> {
    if (USE_MOCK_DATA) {
      await simulateMockDelay(100, signal);
      throw new ApiClientError({
        status: 503,
        code: 'MOCK_MODE_NO_DOWNLOAD',
        message: 'Raster downloads require FastAPI backend (VITE_USE_MOCK_DATA=false).',
      });
    }

    return apiRequest<AssetDownloadResponse>(
      `/scenes/${encodeURIComponent(sceneId)}/assets/${encodeURIComponent(assetKey)}/download`,
      {
        method: 'POST',
        signal,
        timeoutMs: 130000,
      }
    );
  },

  async downloadB02Asset(
    sceneId: string,
    assetKey: string,
    signal?: AbortSignal
  ): Promise<AssetDownloadResponse> {
    return this.downloadAsset(sceneId, assetKey, signal);
  },

  async inspectSceneAsset(
    sceneId: string,
    assetKey: string,
    signal?: AbortSignal
  ): Promise<RasterInspectionResponse> {
    if (USE_MOCK_DATA) {
      await simulateMockDelay(100, signal);
      throw new ApiClientError({
        status: 503,
        code: 'MOCK_MODE_NO_INSPECT',
        message: 'Raster inspection requires FastAPI backend (VITE_USE_MOCK_DATA=false).',
      });
    }

    return apiRequest<RasterInspectionResponse>(
      `/scenes/${encodeURIComponent(sceneId)}/assets/${encodeURIComponent(assetKey)}/inspect`,
      { signal }
    );
  },

  async processSceneIndices(
    sceneId: string,
    signal?: AbortSignal
  ): Promise<SceneIndicesResponse> {
    if (USE_MOCK_DATA) {
      await simulateMockDelay(100, signal);
      throw new ApiClientError({
        status: 503,
        code: 'MOCK_MODE_NO_SPECTRAL_PROCESSING',
        message: 'Spectral index processing requires FastAPI backend (VITE_USE_MOCK_DATA=false).',
      });
    }

    return apiRequest<SceneIndicesResponse>(
      `/scenes/${encodeURIComponent(sceneId)}/process-indices`,
      {
        method: 'POST',
        signal,
        timeoutMs: 180000,
      }
    );
  },

  async getSceneIndices(
    sceneId: string,
    signal?: AbortSignal
  ): Promise<SceneIndicesResponse> {
    if (USE_MOCK_DATA) {
      await simulateMockDelay(100, signal);
      throw new ApiClientError({
        status: 503,
        code: 'MOCK_MODE_NO_SPECTRAL_PROCESSING',
        message: 'Spectral index status requires FastAPI backend (VITE_USE_MOCK_DATA=false).',
      });
    }

    return apiRequest<SceneIndicesResponse>(
      `/scenes/${encodeURIComponent(sceneId)}/indices`,
      { signal }
    );
  },

  async processCloudMask(
    sceneId: string,
    signal?: AbortSignal
  ): Promise<SceneCloudMaskResponse> {
    if (USE_MOCK_DATA) {
      await simulateMockDelay(100, signal);
      throw new ApiClientError({
        status: 503,
        code: 'MOCK_MODE_NO_CLOUD_MASK',
        message: 'SCL cloud masking requires FastAPI backend (VITE_USE_MOCK_DATA=false).',
      });
    }

    return apiRequest<SceneCloudMaskResponse>(
      `/scenes/${encodeURIComponent(sceneId)}/process-cloud-mask`,
      {
        method: 'POST',
        signal,
        timeoutMs: 180000,
      }
    );
  },

  async getCloudMask(
    sceneId: string,
    signal?: AbortSignal
  ): Promise<SceneCloudMaskResponse> {
    if (USE_MOCK_DATA) {
      await simulateMockDelay(100, signal);
      throw new ApiClientError({
        status: 503,
        code: 'MOCK_MODE_NO_CLOUD_MASK',
        message: 'SCL cloud mask status requires FastAPI backend (VITE_USE_MOCK_DATA=false).',
      });
    }

    return apiRequest<SceneCloudMaskResponse>(
      `/scenes/${encodeURIComponent(sceneId)}/cloud-mask`,
      { signal }
    );
  },

  async processAlignment(
    sceneId: string,
    signal?: AbortSignal
  ): Promise<SceneAlignmentResponse> {
    if (USE_MOCK_DATA) {
      await simulateMockDelay(100, signal);
      throw new ApiClientError({
        status: 503,
        code: 'MOCK_MODE_NO_ALIGNMENT',
        message: 'Raster alignment requires FastAPI backend (VITE_USE_MOCK_DATA=false).',
      });
    }

    return apiRequest<SceneAlignmentResponse>(
      `/scenes/${encodeURIComponent(sceneId)}/process-alignment`,
      {
        method: 'POST',
        signal,
        timeoutMs: 180000,
      }
    );
  },

  async getAlignment(
    sceneId: string,
    signal?: AbortSignal
  ): Promise<SceneAlignmentResponse> {
    if (USE_MOCK_DATA) {
      await simulateMockDelay(100, signal);
      throw new ApiClientError({
        status: 503,
        code: 'MOCK_MODE_NO_ALIGNMENT',
        message: 'Raster alignment status requires FastAPI backend (VITE_USE_MOCK_DATA=false).',
      });
    }

    return apiRequest<SceneAlignmentResponse>(
      `/scenes/${encodeURIComponent(sceneId)}/alignment`,
      { signal }
    );
  },

  async processStandardIndices(
    sceneId: string,
    signal?: AbortSignal
  ): Promise<SceneStandardIndicesResponse> {
    if (USE_MOCK_DATA) {
      await simulateMockDelay(100, signal);
      throw new ApiClientError({
        status: 503,
        code: 'MOCK_MODE_NO_STANDARD_INDICES',
        message: 'Standard FDI & NDMI processing requires FastAPI backend (VITE_USE_MOCK_DATA=false).',
      });
    }

    return apiRequest<SceneStandardIndicesResponse>(
      `/scenes/${encodeURIComponent(sceneId)}/process-standard-indices`,
      {
        method: 'POST',
        signal,
        timeoutMs: 180000,
      }
    );
  },

  async getStandardIndices(
    sceneId: string,
    signal?: AbortSignal
  ): Promise<SceneStandardIndicesResponse> {
    if (USE_MOCK_DATA) {
      await simulateMockDelay(100, signal);
      throw new ApiClientError({
        status: 503,
        code: 'MOCK_MODE_NO_STANDARD_INDICES',
        message: 'Standard FDI & NDMI status requires FastAPI backend (VITE_USE_MOCK_DATA=false).',
      });
    }

    return apiRequest<SceneStandardIndicesResponse>(
      `/scenes/${encodeURIComponent(sceneId)}/standard-indices`,
      { signal }
    );
  },

  async processWaterMask(
    sceneId: string,
    signal?: AbortSignal
  ): Promise<SceneWaterMaskResponse> {
    if (USE_MOCK_DATA) {
      await simulateMockDelay(100, signal);
      throw new ApiClientError({
        status: 503,
        code: 'MOCK_MODE_NO_WATER_MASK',
        message: 'SCL water masking requires FastAPI backend (VITE_USE_MOCK_DATA=false).',
      });
    }

    return apiRequest<SceneWaterMaskResponse>(
      `/scenes/${encodeURIComponent(sceneId)}/process-water-mask`,
      {
        method: 'POST',
        signal,
        timeoutMs: 180000,
      }
    );
  },

  async getWaterMask(
    sceneId: string,
    signal?: AbortSignal
  ): Promise<SceneWaterMaskResponse> {
    if (USE_MOCK_DATA) {
      await simulateMockDelay(100, signal);
      throw new ApiClientError({
        status: 503,
        code: 'MOCK_MODE_NO_WATER_MASK',
        message: 'SCL water mask status requires FastAPI backend (VITE_USE_MOCK_DATA=false).',
      });
    }

    return apiRequest<SceneWaterMaskResponse>(
      `/scenes/${encodeURIComponent(sceneId)}/water-mask`,
      { signal }
    );
  },

  async processConfounders(
    sceneId: string,
    signal?: AbortSignal
  ): Promise<SceneConfoundersResponse> {
    if (USE_MOCK_DATA) {
      await simulateMockDelay(100, signal);
      throw new ApiClientError({
        status: 503,
        code: 'MOCK_MODE_NO_CONFOUNDERS',
        message: 'Spectral confounder analysis requires FastAPI backend (VITE_USE_MOCK_DATA=false).',
      });
    }

    return apiRequest<SceneConfoundersResponse>(
      `/scenes/${encodeURIComponent(sceneId)}/process-confounders`,
      {
        method: 'POST',
        signal,
        timeoutMs: 180000,
      }
    );
  },

  async getConfounders(
    sceneId: string,
    signal?: AbortSignal
  ): Promise<SceneConfoundersResponse> {
    if (USE_MOCK_DATA) {
      await simulateMockDelay(100, signal);
      throw new ApiClientError({
        status: 503,
        code: 'MOCK_MODE_NO_CONFOUNDERS',
        message: 'Spectral confounder status requires FastAPI backend (VITE_USE_MOCK_DATA=false).',
      });
    }

    return apiRequest<SceneConfoundersResponse>(
      `/scenes/${encodeURIComponent(sceneId)}/confounders`,
      { signal }
    );
  },

  async processCandidates(
    sceneId: string,
    payload: import('../types/scene').CandidateExtractionRequest = {},
    signal?: AbortSignal
  ): Promise<import('../types/scene').SceneCandidatesResponse> {
    if (USE_MOCK_DATA) {
      throw new Error('Floating material candidate extraction requires live backend API mode.');
    }
    return apiRequest<import('../types/scene').SceneCandidatesResponse>(
      `/scenes/${encodeURIComponent(sceneId)}/process-candidates`,
      {
        method: 'POST',
        body: payload,
        signal,
      }
    );
  },

  async getCandidates(
    sceneId: string,
    params: {
      min_area_m2?: number;
      min_mean_fdi?: number;
      max_ambiguity?: number;
      limit?: number;
      offset?: number;
    } = {},
    signal?: AbortSignal
  ): Promise<import('../types/scene').SceneCandidatesResponse> {
    if (USE_MOCK_DATA) {
      return {
        scene_id: sceneId,
        scene_identifier: sceneId,
        processing_version: '3.5.5',
        status: 'not_processed',
        is_heuristic_candidate_only: true,
        disclaimer:
          'Potential Floating Material Candidate: This region exhibits spectral characteristics selected by experimental heuristic thresholds. It is not a confirmed marine plastic detection. Similar spectral responses may occur from natural floating vegetation, seaweed, foam, turbidity, sediment and other surface conditions. Field verification and validated AI classification are required.',
        thresholds: {},
        exclusion_counts: null,
        candidate_count: 0,
        total_matching_candidates: 0,
        total_candidate_area_m2: 0,
        total_candidate_area_ha: 0,
        preview_url: null,
        geojson_url: null,
        processing_duration_ms: null,
        processed_at_utc: null,
        error_message: null,
        candidates: [],
      };
    }
    const qs = new URLSearchParams();
    if (params.min_area_m2 !== undefined) qs.set('min_area_m2', String(params.min_area_m2));
    if (params.min_mean_fdi !== undefined) qs.set('min_mean_fdi', String(params.min_mean_fdi));
    if (params.max_ambiguity !== undefined) qs.set('max_ambiguity', String(params.max_ambiguity));
    if (params.limit !== undefined) qs.set('limit', String(params.limit));
    if (params.offset !== undefined) qs.set('offset', String(params.offset));
    const query = qs.toString();
    return apiRequest<import('../types/scene').SceneCandidatesResponse>(
      `/scenes/${encodeURIComponent(sceneId)}/candidates${query ? `?${query}` : ''}`,
      { signal }
    );
  },

  async getCandidatesGeoJson(
    sceneId: string,
    signal?: AbortSignal
  ): Promise<import('../types/scene').CandidateGeoJsonFeatureCollection> {
    if (USE_MOCK_DATA) {
      throw new Error('Floating material candidate GeoJSON requires live backend API mode.');
    }
    return apiRequest<import('../types/scene').CandidateGeoJsonFeatureCollection>(
      `/scenes/${encodeURIComponent(sceneId)}/candidates.geojson`,
      { signal }
    );
  },
};
