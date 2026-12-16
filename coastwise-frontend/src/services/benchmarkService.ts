import { apiRequest, USE_MOCK_DATA } from './apiClient';
import type {
  BenchmarkListResponse,
  BenchmarkQualityResponse,
  CalibrationReport,
  GeneralizationResponse,
  ModelsListResponse,
  ScenePredictionsListResponse,
} from '../types/benchmark';

export const benchmarkService = {
  async listBenchmarks(signal?: AbortSignal): Promise<BenchmarkListResponse> {
    if (USE_MOCK_DATA) {
      return {
        version: '1.0.0',
        taxonomy_version: '3.7.0',
        normalized_classes: {},
        datasets: [],
      };
    }
    return apiRequest<BenchmarkListResponse>('/benchmarks', { signal });
  },

  async getBenchmarkQuality(
    benchmarkId: string,
    signal?: AbortSignal
  ): Promise<BenchmarkQualityResponse> {
    if (USE_MOCK_DATA) {
      throw new Error('Benchmark quality inspection requires live backend API mode.');
    }
    return apiRequest<BenchmarkQualityResponse>(
      `/benchmarks/${encodeURIComponent(benchmarkId)}/quality`,
      { signal }
    );
  },

  async listModels(signal?: AbortSignal): Promise<ModelsListResponse> {
    if (USE_MOCK_DATA) {
      return { xgboost_available: false, jobs: {}, models: [] };
    }
    return apiRequest<ModelsListResponse>('/models', { signal });
  },

  async trainModel(
    payload: { benchmark_id: string; model_type: 'random_forest' | 'xgboost' },
    signal?: AbortSignal
  ): Promise<{ job_key: string; status: string }> {
    if (USE_MOCK_DATA) {
      throw new Error('Model training requires live backend API mode.');
    }
    return apiRequest<{ job_key: string; status: string }>('/models/train', {
      method: 'POST',
      body: payload,
      signal,
    });
  },

  async calibrateModel(
    modelId: string,
    method: 'sigmoid' | 'isotonic' | 'temperature' = 'sigmoid',
    signal?: AbortSignal
  ): Promise<CalibrationReport> {
    if (USE_MOCK_DATA) {
      throw new Error('Model calibration requires live backend API mode.');
    }
    return apiRequest<CalibrationReport>(`/models/${encodeURIComponent(modelId)}/calibrate`, {
      method: 'POST',
      body: { method },
      signal,
    });
  },

  async getModelGeneralization(
    modelId: string,
    signal?: AbortSignal
  ): Promise<GeneralizationResponse> {
    if (USE_MOCK_DATA) {
      throw new Error('Generalization report requires live backend API mode.');
    }
    return apiRequest<GeneralizationResponse>(
      `/models/${encodeURIComponent(modelId)}/generalization`,
      { signal }
    );
  },

  async predictScene(
    sceneId: string,
    payload: { model_id: string; use_calibrated?: boolean; abstention_threshold?: number },
    signal?: AbortSignal
  ): Promise<{ status: string; scene_id: string; model_id: string }> {
    if (USE_MOCK_DATA) {
      throw new Error('Coastal scene inference requires live backend API mode.');
    }
    return apiRequest<{ status: string; scene_id: string; model_id: string }>(
      `/scenes/${encodeURIComponent(sceneId)}/predict`,
      {
        method: 'POST',
        body: payload,
        signal,
      }
    );
  },

  async listScenePredictions(
    sceneId: string,
    signal?: AbortSignal
  ): Promise<ScenePredictionsListResponse> {
    if (USE_MOCK_DATA) {
      return { scene_id: sceneId, scene_identifier: sceneId, count: 0, predictions: [] };
    }
    return apiRequest<ScenePredictionsListResponse>(
      `/scenes/${encodeURIComponent(sceneId)}/predictions`,
      { signal }
    );
  },
};
