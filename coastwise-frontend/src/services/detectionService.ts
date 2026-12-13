import { DETECTIONS } from '../data/mockMarineData';
import { ApiClientError } from '../types/api';
import type { PaginatedResponse } from '../types/api';
import type {
  DetectionApiDto,
  DetectionDetailApiDto,
  DetectionFeature,
  DetectionQueryParams,
  SpectralProfileResponse,
} from '../types/detection';
import { apiRequest, simulateMockDelay, USE_MOCK_DATA } from './apiClient';

const mapDetectionDto = (
  dto: DetectionApiDto | DetectionDetailApiDto
): DetectionFeature => {
  const probs = dto.class_probabilities || {};
  const spectral =
    'spectral_measurements' in dto && dto.spectral_measurements.length > 0
      ? dto.spectral_measurements.map((s) => ({
          band: s.band_name,
          wavelengthNm: s.wavelength_nm ?? 0,
          observed: s.observed_value,
          plasticRef: s.plastic_ref_value ?? s.observed_value,
          seaweedRef: s.seaweed_ref_value ?? s.observed_value,
        }))
      : [];

  const firstSpec =
    'spectral_measurements' in dto ? dto.spectral_measurements[0] : undefined;

  return {
    id: dto.external_code,
    uuid: dto.id,
    name: dto.name,
    basin: dto.basin_id,
    coordinates: dto.location_geojson?.coordinates ?? [dto.longitude, dto.latitude],
    polygon: dto.boundary_geojson?.coordinates?.[0] ?? [
      [dto.longitude - 0.05, dto.latitude - 0.03],
      [dto.longitude + 0.05, dto.latitude - 0.03],
      [dto.longitude + 0.05, dto.latitude + 0.03],
      [dto.longitude - 0.05, dto.latitude + 0.03],
      [dto.longitude - 0.05, dto.latitude - 0.03],
    ],
    classification: dto.detection_class,
    confidence: dto.confidence_score,
    classProbabilities: {
      plastic: probs.plastic ?? 0,
      seaweed: probs.seaweed ?? 0,
      foam: probs.foam ?? 0,
      wave_glint: probs.wave_glint ?? 0,
    },
    areaM2: dto.estimated_area_m2,
    estimatedMassKg: dto.estimated_mass_kg,
    sensor: dto.satellite_source,
    acquiredAtUtc: dto.detected_at_utc,
    indices: {
      fdi: firstSpec?.fdi ?? 0,
      ndvi: firstSpec?.ndvi ?? 0,
      ndwi: firstSpec?.ndwi ?? 0,
      sarVvDb: -11.4,
      sarVhDb: -19.2,
    },
    spectralProfile: spectral,
    metOcean: {
      currentSpeedMs: 0.78,
      currentDirDeg: 235,
      windSpeedMs: 7.4,
      windDirDeg: 45,
      waveHeightM: 1.5,
      sstC: 28.3,
    },
    isSynthetic: dto.is_synthetic,
    provenanceNote:
      typeof dto.provenance?.scientific_note === 'string'
        ? dto.provenance.scientific_note
        : undefined,
  };
};

export const detectionService = {
  async getDetections(
    params: DetectionQueryParams = {},
    signal?: AbortSignal
  ): Promise<DetectionFeature[]> {
    if (USE_MOCK_DATA) {
      await simulateMockDelay(180, signal);
      return DETECTIONS.filter((d) => {
        if (params.basin && d.basin !== params.basin) return false;
        if (params.classes && !params.classes.includes(d.classification)) return false;
        if (params.minConfidence !== undefined && d.confidence < params.minConfidence) {
          return false;
        }
        if (params.sensor && d.sensor !== params.sensor) return false;
        return true;
      });
    }

    const res = await apiRequest<PaginatedResponse<DetectionApiDto>>('/detections', {
      query: {
        basin_id: params.basin,
        min_confidence: params.minConfidence,
        detection_class:
          params.classes && params.classes.length === 1 ? params.classes[0] : undefined,
        limit: 100,
        offset: 0,
      },
      signal,
    });

    const mapped = res.items.map(mapDetectionDto);
    if (params.classes && params.classes.length > 0) {
      return mapped.filter((d) => params.classes!.includes(d.classification));
    }
    return mapped;
  },

  async getDetectionById(id: string, signal?: AbortSignal): Promise<DetectionFeature> {
    if (USE_MOCK_DATA) {
      await simulateMockDelay(100, signal);
      const found = DETECTIONS.find((d) => d.id === id);
      if (!found) {
        throw new ApiClientError({
          status: 404,
          code: 'DETECTION_NOT_FOUND',
          message: `Detection ${id} not found in mock catalog.`,
        });
      }
      return found;
    }

    const dto = await apiRequest<DetectionDetailApiDto>(
      `/detections/${encodeURIComponent(id)}`,
      { signal }
    );
    return mapDetectionDto(dto);
  },

  async getDetectionSpectral(
    id: string,
    signal?: AbortSignal
  ): Promise<SpectralProfileResponse> {
    const det = await this.getDetectionById(id, signal);
    return {
      detectionId: det.id,
      sensor: det.sensor,
      indices: det.indices,
      spectralProfile: det.spectralProfile,
    };
  },
};
