import { basinService } from '../services/basinService';
import type { BasinRegion } from '../types/basin';
import { useAsyncQuery } from './useAsyncQuery';

export function useBasins() {
  return useAsyncQuery<BasinRegion[]>(
    (signal) => basinService.getBasins(signal),
    [],
    []
  );
}
