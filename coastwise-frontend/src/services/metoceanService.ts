import { environmentService } from './environmentService';
import type { CurrentVectorPoint, MetoceanQueryParams } from '../types/metocean';

export const metoceanService = {
  async getMetoceanVectors(
    params: MetoceanQueryParams = {},
    signal?: AbortSignal
  ): Promise<CurrentVectorPoint[]> {
    return environmentService.getObservations(params, signal);
  },
};
