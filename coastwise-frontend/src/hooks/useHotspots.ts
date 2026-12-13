import { useCallback, useEffect, useState } from 'react';
import { hotspotService } from '../services/hotspotService';
import { USE_MOCK_DATA } from '../services/apiClient';
import type {
  CoastalHotspot,
  HotspotQueryParams,
  VerificationStatus,
} from '../types/hotspot';

export function useHotspots(params: HotspotQueryParams) {
  const [data, setData] = useState<CoastalHotspot[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [reloadToken, setReloadToken] = useState<number>(0);
  const requestKey = `${params.basin ?? ''}:${params.priority ?? ''}:${params.verificationStatus ?? ''}:${reloadToken}`;
  const [settledKey, setSettledKey] = useState<string>('');

  const refetch = useCallback(() => {
    setReloadToken((t) => t + 1);
  }, []);

  useEffect(() => {
    const controller = new AbortController();

    hotspotService
      .getHotspots(params, controller.signal)
      .then((res) => {
        if (!controller.signal.aborted) {
          setData(res);
          setError(null);
          setSettledKey(requestKey);
        }
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        setError(err instanceof Error ? err.message : 'Failed to fetch coastal hotspots.');
        setSettledKey(requestKey);
      });

    return () => controller.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [requestKey]);

  const updateStatus = useCallback(async (id: string, verificationStatus: VerificationStatus) => {
    setError(null);
    const updated = await hotspotService.updateHotspotStatus(id, { verificationStatus });
    setData((prev) => prev.map((h) => (h.id === id ? updated : h)));
    return updated;
  }, []);

  return {
    data,
    isLoading: settledKey !== requestKey,
    error,
    source: USE_MOCK_DATA ? ('mock' as const) : ('fastapi' as const),
    refetch,
    updateStatus,
  };
}
