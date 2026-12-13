import {
  BASIN_REGIONS,
  COASTAL_HOTSPOTS,
  CURRENT_VECTORS,
  DETECTIONS,
  INITIAL_COPILOT_MESSAGES,
} from '../data/mockMarineData';
import type { ChatMessage, CopilotQueryPayload, CopilotQueryResponse } from '../types/copilot';
import { apiRequest, simulateMockDelay, USE_MOCK_DATA } from './apiClient';

const buildMockCopilotMessage = (payload: CopilotQueryPayload): ChatMessage => {
  const lower = payload.query.toLowerCase();
  const nowUtc = new Date().toISOString().slice(11, 16) + ' UTC';
  const activeBasin =
    BASIN_REGIONS.find((b) => b.id === payload.basinId) ?? BASIN_REGIONS[0];
  const basinHotspots = COASTAL_HOTSPOTS.filter((h) => h.basin === payload.basinId);
  const topHotspot =
    basinHotspots.find((h) => h.id === payload.selectedHotspotId) ??
    basinHotspots[0] ??
    COASTAL_HOTSPOTS[0];
  const basinDetections = DETECTIONS.filter((d) => d.basin === payload.basinId);
  const focusDet =
    DETECTIONS.find((d) => d.id === payload.selectedDetectionId) ??
    basinDetections[0] ??
    DETECTIONS[0];

  if (lower.includes('fdi') || lower.includes('sargassum') || lower.includes('seaweed')) {
    return {
      id: `msg-${Date.now()}`,
      role: 'assistant',
      timestamp: nowUtc,
      content: `In ${focusDet.name} (${focusDet.id}), Floating Debris Index (FDI = ${focusDet.indices.fdi.toFixed(3)}) and moderate NDVI (${focusDet.indices.ndvi.toFixed(2)}) separate synthetic polymer aggregations from Sargassum mats (typically NDVI > 0.45 with a steep B6–B8 red-edge). Sentinel-1 SAR VV backscatter (${focusDet.indices.sarVvDb} dB) confirms persistent surface roughness damping.`,
      mcpCalls: [
        {
          server: 'coastwise-postgis',
          tool: 'get_spectral_indices',
          querySummary: `detection_id='${focusDet.id}'`,
          latencyMs: 29,
          recordCount: 1,
        },
        {
          server: 'science-rag',
          tool: 'retrieve_evidence',
          querySummary: "topic='FDI vs NDVI plastic seaweed discrimination'",
          latencyMs: 52,
          recordCount: 2,
        },
      ],
      citations: [
        {
          id: 'cit-fdi',
          title: 'Sentinel-2 Floating Debris Index (FDI) for Marine Plastic Detection',
          source: 'Biermann et al., Scientific Reports',
          year: 2020,
          relevance: 'Demonstrates NIR–SWIR baseline subtraction for plastic vs. macroalgae',
        },
      ],
      actions: [
        {
          label: `Inspect ${focusDet.id}`,
          type: 'fly_to_detection',
          targetId: focusDet.id,
        },
      ],
    };
  }

  if (
    lower.includes('p1') ||
    lower.includes('stranding') ||
    lower.includes('coastal') ||
    lower.includes('cleanup')
  ) {
    return {
      id: `msg-${Date.now()}`,
      role: 'assistant',
      timestamp: nowUtc,
      content: `Top priority in ${activeBasin.name} is ${topHotspot.sectorName} (${topHotspot.priority}, ${Math.round(topHotspot.strandingProbability * 100)}% stranding probability). OpenDrift PlastDrift projects peak landfall at T+${topHotspot.peakForecastHour}h (${topHotspot.predictedArrivalWindow}) with an estimated ${topHotspot.estimatedLoadKgPerKm} kg/km load. Recommended action: ${topHotspot.recommendedAction}`,
      mcpCalls: [
        {
          server: 'coastwise-opendrift',
          tool: 'rank_coastal_stranding',
          querySummary: `basin='${activeBasin.id}', horizon=72h`,
          latencyMs: 47,
          recordCount: basinHotspots.length,
        },
        {
          server: 'coastwise-postgis',
          tool: 'get_sensitivity_layers',
          querySummary: `sector_id='${topHotspot.id}'`,
          latencyMs: 21,
          recordCount: topHotspot.sensitivityTags.length,
        },
      ],
      actions: [
        {
          label: `Fly to ${topHotspot.id}`,
          type: 'fly_to_hotspot',
          targetId: topHotspot.id,
        },
        {
          label: `Jump to T+${topHotspot.peakForecastHour}h`,
          type: 'set_forecast_hour',
          forecastHour: topHotspot.peakForecastHour,
        },
        {
          label: 'Open Risk Matrix',
          type: 'switch_mode',
          mode: 'coastal_risk',
        },
      ],
    };
  }

  return {
    id: `msg-${Date.now()}`,
    role: 'assistant',
    timestamp: nowUtc,
    content: `Active telemetry for ${activeBasin.name} (${activeBasin.activePass}): mean surface current is ${activeBasin.metOceanSummary.currentKnots} kt with ERA5 10m winds at ${activeBasin.metOceanSummary.windKnots} kt and INCOIS Hs ${activeBasin.metOceanSummary.waveHeightM} m. ${basinDetections.filter((d) => d.classification === 'plastic').length} confirmed plastic aggregations are currently tracked.`,
    mcpCalls: [
      {
        server: 'copernicus-metocean',
        tool: 'get_basin_forcing',
        querySummary: `basin='${activeBasin.id}', sources=['CMEMS','ERA5','INCOIS']`,
        latencyMs: 44,
        recordCount: CURRENT_VECTORS.length,
      },
    ],
    actions: [
      {
        label: 'View Drift Forecast (T+48h)',
        type: 'set_forecast_hour',
        forecastHour: 48,
      },
    ],
  };
};

export const copilotService = {
  getInitialMessages(): ChatMessage[] {
    if (USE_MOCK_DATA) {
      return INITIAL_COPILOT_MESSAGES;
    }
    return [
      {
        id: 'msg-system-ready',
        role: 'assistant',
        timestamp: new Date().toISOString().slice(11, 16) + ' UTC',
        content:
          'COASTWISE AI Analyst connected to FastAPI RAG + MCP backend. Ask about active detections, OpenDrift trajectories, or coastal risk sectors.',
      },
    ];
  },

  async queryCopilot(
    payload: CopilotQueryPayload,
    signal?: AbortSignal
  ): Promise<CopilotQueryResponse> {
    if (USE_MOCK_DATA) {
      await simulateMockDelay(340, signal);
      return { message: buildMockCopilotMessage(payload) };
    }

    return apiRequest<CopilotQueryResponse>('/api/copilot/query', {
      method: 'POST',
      body: {
        query: payload.query,
        basin_id: payload.basinId,
        forecast_hour: payload.forecastHour,
        selected_detection_id: payload.selectedDetectionId ?? null,
        selected_hotspot_id: payload.selectedHotspotId ?? null,
      },
      signal,
    });
  },
};
