import { metoceanService } from '../services/metoceanService';
import type { CurrentVectorPoint, MetoceanQueryParams } from '../types/metocean';
import { useAsyncQuery } from './useAsyncQuery';

export function useMetoceanVectors(params: MetoceanQueryParams) {
  return useAsyncQuery<CurrentVectorPoint[]>(
    (signal) => metoceanService.getMetoceanVectors(params, signal),
    [],
    [params.basin, params.timestampUtc]
  );
}
