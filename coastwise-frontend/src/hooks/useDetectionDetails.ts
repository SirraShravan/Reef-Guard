import { useCallback, useEffect, useState } from 'react';
import { detectionService } from '../services/detectionService';
import { USE_MOCK_DATA } from '../services/apiClient';
import type { DataHookState } from '../types/api';
import type { DetectionFeature } from '../types/detection';

export function useDetectionDetails(
  detectionId: string | null
): DataHookState<DetectionFeature | null> {
  const [data, setData] = useState<DetectionFeature | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [reloadToken, setReloadToken] = useState<number>(0);
  const requestKey = detectionId ? `${detectionId}:${reloadToken}` : '';
  const [settledKey, setSettledKey] = useState<string>('');

  const refetch = useCallback(() => {
    setReloadToken((t) => t + 1);
  }, []);

  useEffect(() => {
    if (!detectionId) return;

    const controller = new AbortController();

    detectionService
      .getDetectionById(detectionId, controller.signal)
      .then((res) => {
        if (!controller.signal.aborted) {
          setData(res);
          setError(null);
          setSettledKey(requestKey);
        }
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        setError(err instanceof Error ? err.message : 'Failed to load detection details.');
        setSettledKey(requestKey);
      });

    return () => controller.abort();
  }, [detectionId, requestKey]);

  return {
    data: detectionId ? data : null,
    isLoading: Boolean(detectionId) && settledKey !== requestKey,
    error: detectionId ? error : null,
    source: USE_MOCK_DATA ? 'mock' : 'fastapi',
    refetch,
  };
}
