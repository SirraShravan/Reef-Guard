import { useCallback, useEffect, useState } from 'react';
import { USE_MOCK_DATA } from '../services/apiClient';
import type { DataHookState } from '../types/api';

export function useAsyncQuery<T>(
  fetcher: (signal: AbortSignal) => Promise<T>,
  initialData: T,
  deps: unknown[]
): DataHookState<T> {
  const [data, setData] = useState<T>(initialData);
  const [error, setError] = useState<string | null>(null);
  const [reloadToken, setReloadToken] = useState<number>(0);
  const requestKey = `${JSON.stringify(deps)}:${reloadToken}`;
  const [settledKey, setSettledKey] = useState<string>('');

  const refetch = useCallback(() => {
    setReloadToken((t) => t + 1);
  }, []);

  useEffect(() => {
    const controller = new AbortController();

    fetcher(controller.signal)
      .then((result) => {
        if (!controller.signal.aborted) {
          setData(result);
          setError(null);
          setSettledKey(requestKey);
        }
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        const message =
          err instanceof Error ? err.message : 'Unexpected error fetching data.';
        setError(message);
        setSettledKey(requestKey);
      });

    return () => controller.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [requestKey]);

  return {
    data,
    isLoading: settledKey !== requestKey,
    error,
    source: USE_MOCK_DATA ? 'mock' : 'fastapi',
    refetch,
  };
}
