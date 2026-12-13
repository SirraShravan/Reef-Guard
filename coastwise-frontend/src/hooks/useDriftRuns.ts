import { useCallback, useEffect, useState } from 'react';
import { driftService } from '../services/driftService';
import { USE_MOCK_DATA } from '../services/apiClient';
import type {
  CreateDriftRunPayload,
  DriftRunQueryParams,
  DriftSimulationRun,
} from '../types/drift';

export function useDriftRuns(params: DriftRunQueryParams) {
  const [data, setData] = useState<DriftSimulationRun[]>([]);
  const [isSimulating, setIsSimulating] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [reloadToken, setReloadToken] = useState<number>(0);
  const requestKey = `${params.basin ?? ''}:${params.detectionId ?? ''}:${reloadToken}`;
  const [settledKey, setSettledKey] = useState<string>('');

  const refetch = useCallback(() => {
    setReloadToken((t) => t + 1);
  }, []);

  useEffect(() => {
    const controller = new AbortController();

    driftService
      .getDriftRuns(params, controller.signal)
      .then((res) => {
        if (!controller.signal.aborted) {
          setData(res);
          setError(null);
          setSettledKey(requestKey);
        }
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        setError(err instanceof Error ? err.message : 'Failed to fetch drift runs.');
        setSettledKey(requestKey);
      });

    return () => controller.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [requestKey]);

  const runSimulation = useCallback(async (payload: CreateDriftRunPayload) => {
    setIsSimulating(true);
    setError(null);
    try {
      const created = await driftService.createDriftRun(payload);
      setData((prev) => {
        const exists = prev.some((r) => r.runId === created.runId);
        return exists
          ? prev.map((r) => (r.runId === created.runId ? created : r))
          : [created, ...prev];
      });
      return created;
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'OpenDrift simulation failed.';
      setError(msg);
      throw err;
    } finally {
      setIsSimulating(false);
    }
  }, []);

  return {
    data,
    isLoading: settledKey !== requestKey,
    isSimulating,
    error,
    source: USE_MOCK_DATA ? ('mock' as const) : ('fastapi' as const),
    refetch,
    runSimulation,
  };
}
