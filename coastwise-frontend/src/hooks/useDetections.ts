import { detectionService } from '../services/detectionService';
import type { DetectionFeature, DetectionQueryParams } from '../types/detection';
import { useAsyncQuery } from './useAsyncQuery';

export function useDetections(params: DetectionQueryParams) {
  const classesKey = params.classes?.slice().sort().join(',') ?? '';
  return useAsyncQuery<DetectionFeature[]>(
    (signal) => detectionService.getDetections(params, signal),
    [],
    [params.basin, classesKey, params.minConfidence, params.sensor]
  );
}
