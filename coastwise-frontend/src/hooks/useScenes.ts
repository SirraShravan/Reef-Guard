import { useCallback, useEffect, useState } from 'react';
import { sceneService } from '../services/sceneService';
import { USE_MOCK_DATA } from '../services/apiClient';
import type { BasinId } from '../types/basin';
import type {
  SatelliteSceneItem,
  SceneDiscoverPayload,
  SceneDiscoverResponse,
} from '../types/scene';

export function useScenes(basinId: BasinId) {
  const [data, setData] = useState<SatelliteSceneItem[]>([]);
  const [isDiscovering, setIsDiscovering] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [reloadToken, setReloadToken] = useState<number>(0);
  const requestKey = `${basinId}:${reloadToken}`;
  const [settledKey, setSettledKey] = useState<string>('');

  const refetch = useCallback(() => {
    setReloadToken((t) => t + 1);
  }, []);

  useEffect(() => {
    const controller = new AbortController();

    sceneService
      .getScenes({ basinId, limit: 30 }, controller.signal)
      .then((items) => {
        if (!controller.signal.aborted) {
          setData(items);
          setError(null);
          setSettledKey(requestKey);
        }
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        setError(err instanceof Error ? err.message : 'Failed to load satellite scenes.');
        setSettledKey(requestKey);
      });

    return () => controller.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [requestKey]);

  const discover = useCallback(
    async (payload: SceneDiscoverPayload): Promise<SceneDiscoverResponse> => {
      setIsDiscovering(true);
      setError(null);
      try {
        const result = await sceneService.discoverScenes(payload);
        setReloadToken((t) => t + 1);
        return result;
      } catch (err: unknown) {
        const msg = err instanceof Error ? err.message : 'Failed to discover Sentinel-2 scenes.';
        setError(msg);
        throw err;
      } finally {
        setIsDiscovering(false);
      }
    },
    []
  );

  return {
    data,
    isLoading: settledKey !== requestKey,
    isDiscovering,
    error,
    source: USE_MOCK_DATA ? ('mock' as const) : ('fastapi' as const),
    refetch,
    discover,
  };
}
