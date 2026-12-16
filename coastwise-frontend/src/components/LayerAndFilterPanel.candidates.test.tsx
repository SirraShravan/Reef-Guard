import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { LayerAndFilterPanel } from './LayerAndFilterPanel';
import type {
  DebrisClass,
  LayerVisibilityState,
  SatelliteSceneItem,
  SceneAssetsResponse,
} from '../types/coastwise';
import type { FloatingCandidateSummary, SceneCandidatesResponse } from '../types/scene';

const SCENE_ID = 'S2C_MSIL2A_20261213T051221_N0513_R019_T44QLE_20261213T080954';

const DISCLAIMER =
  'Potential Floating Material Candidate: This region exhibits spectral characteristics selected by experimental heuristic thresholds. It is not a confirmed marine plastic detection. Similar spectral responses may occur from natural floating vegetation, seaweed, foam, turbidity, sediment and other surface conditions. Field verification and validated AI classification are required.';

const defaultLayers: LayerVisibilityState = {
  sentinel2Optical: true,
  sentinel1Sar: false,
  openDriftPlumes: true,
  oceanCurrents: true,
  windVectors: false,
  coastalRiskZones: true,
  bathymetryGrid: false,
};

const defaultClasses: Record<DebrisClass, boolean> = {
  plastic: true,
  seaweed: true,
  foam: false,
  wave_glint: false,
};

const mockScene: SatelliteSceneItem = {
  id: '00000000-0000-0000-0000-000000000505',
  scene_identifier: SCENE_ID,
  sensor: 'MSI',
  platform: 'Sentinel-2C',
  acquired_at_utc: '2026-12-13T05:12:21Z',
  cloud_cover_pct: 4.2,
  processing_level: 'L2A',
  footprint_geojson: null,
  provider: 'CDSE',
  imagery_downloaded: true,
  is_synthetic: false,
  asset_keys: ['B02_10m', 'B03_10m', 'B04_10m', 'B08_10m'],
};

const mockAssets: SceneAssetsResponse = {
  scene_id: mockScene.id,
  scene_identifier: SCENE_ID,
  sensor: 'MSI',
  platform: 'Sentinel-2C',
  collection: 'sentinel-2-l2a',
  provider: 'CDSE',
  acquired_at_utc: '2026-12-13T05:12:21Z',
  cloud_cover_pct: 4.2,
  imagery_downloaded: true,
  is_synthetic: false,
  validation_status: 'valid',
  available_count: 1,
  missing_count: 0,
  invalid_count: 0,
  unsupported_count: 0,
  provenance_note: 'Metadata',
  assets: [
    {
      band: 'B02',
      asset_key: 'B02_10m',
      status: 'available',
      url: 'https://example.com/B02.jp2',
      media_type: 'image/jp2',
      title: 'B02',
      roles: ['data'],
      resolution_m: 10,
      validation_message: null,
      download_status: 'completed',
      file_size_bytes: 1024,
      sha256: 'abc',
      downloaded_at_utc: '2026-12-13T06:00:00Z',
      download_error: null,
    },
  ],
};

const sampleCandidates: FloatingCandidateSummary[] = [
  {
    candidate_id: 'cand_0001',
    scene_id: mockScene.id,
    scene_identifier: SCENE_ID,
    geometry: {
      type: 'Polygon',
      coordinates: [[[79.1, 17.1], [79.101, 17.1], [79.101, 17.101], [79.1, 17.101], [79.1, 17.1]]],
    },
    centroid: [79.1005, 17.1005],
    representative_point: [79.1005, 17.1005],
    bbox: [79.1, 17.1, 79.101, 17.101],
    pixel_count: 9,
    pixel_area_m2: 100,
    estimated_area_m2: 900,
    estimated_area_ha: 0.09,
    mean_fdi_standard: 0.042,
    max_fdi_standard: 0.055,
    min_fdi_standard: 0.025,
    mean_ndmi: 0.12,
    mean_ndvi: 0.18,
    mean_vegetation_like: 0.21,
    mean_bright_surface: 0.14,
    max_bright_surface: 0.22,
    mean_turbidity_like: 0.19,
    mean_spectral_ambiguity: 0.34,
    quality_flag: 1,
    quality_note: 'Valid water pixel; low spectral ambiguity',
  },
  {
    candidate_id: 'cand_0002',
    scene_id: mockScene.id,
    scene_identifier: SCENE_ID,
    geometry: {
      type: 'Polygon',
      coordinates: [[[79.2, 17.2], [79.201, 17.2], [79.201, 17.201], [79.2, 17.201], [79.2, 17.2]]],
    },
    centroid: [79.2005, 17.2005],
    representative_point: [79.2005, 17.2005],
    bbox: [79.2, 17.2, 79.201, 17.201],
    pixel_count: 5,
    pixel_area_m2: 100,
    estimated_area_m2: 500,
    estimated_area_ha: 0.05,
    mean_fdi_standard: 0.028,
    max_fdi_standard: 0.036,
    min_fdi_standard: 0.015,
    mean_ndmi: 0.08,
    mean_ndvi: 0.11,
    mean_vegetation_like: 0.19,
    mean_bright_surface: 0.11,
    max_bright_surface: 0.18,
    mean_turbidity_like: 0.22,
    mean_spectral_ambiguity: 0.41,
    quality_flag: 1,
    quality_note: 'Valid water pixel; moderate spectral ambiguity',
  },
];

function makeCandidatesResponse(candidates: FloatingCandidateSummary[]): SceneCandidatesResponse {
  const totalM2 = candidates.reduce((acc, c) => acc + c.estimated_area_m2, 0);
  return {
    scene_id: mockScene.id,
    scene_identifier: SCENE_ID,
    processing_version: '3.5.5',
    status: 'completed',
    is_heuristic_candidate_only: true,
    disclaimer: DISCLAIMER,
    thresholds: {
      fdi_min: 0.01,
      spectral_ambiguity_max: 0.75,
      vegetation_like_max: 0.65,
      min_pixel_count: 2,
    },
    exclusion_counts: {
      total_pixels: 10000,
      non_water_pixels: 8000,
      nodata_or_invalid_pixels: 100,
      cloud_or_shadow_pixels: 50,
      below_fdi_threshold_pixels: 1800,
      excluded_by_vegetation_like_pixels: 20,
      excluded_by_bright_surface_pixels: 0,
      excluded_by_ambiguity_pixels: 16,
      candidate_pixels_before_min_size: 16,
      candidate_pixels_final: candidates.reduce((acc, c) => acc + c.pixel_count, 0),
    },
    candidate_count: candidates.length,
    total_matching_candidates: candidates.length,
    total_candidate_area_m2: totalM2,
    total_candidate_area_ha: totalM2 / 10000,
    preview_url: `/api/scenes/${SCENE_ID}/candidates/preview.png`,
    geojson_url: `/api/scenes/${SCENE_ID}/candidates.geojson`,
    processing_duration_ms: 42.5,
    processed_at_utc: '2026-12-13T07:00:00Z',
    error_message: null,
    candidates,
  };
}

describe('LayerAndFilterPanel FLOATING MATERIAL CANDIDATES', () => {
  const originalFetch = globalThis.fetch;

  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    cleanup();
    globalThis.fetch = originalFetch;
  });

  it('handles loading, API error + retry, candidate results, layer toggle, selection and disclaimer', async () => {
    let phase: 'fail' | 'succeed' = 'fail';
    let resolveDeferred: ((res: Response) => void) | null = null;

    globalThis.fetch = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith(`/scenes/${SCENE_ID}/assets`)) {
        return Promise.resolve(
          new Response(JSON.stringify(mockAssets), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          })
        );
      }
      if (url.endsWith(`/scenes/${SCENE_ID}/process-candidates`) && init?.method === 'POST') {
        if (phase === 'fail') {
          return Promise.resolve(
            new Response(JSON.stringify({ detail: 'Confounder rasters missing' }), {
              status: 400,
              headers: { 'Content-Type': 'application/json' },
            })
          );
        }
        return new Promise<Response>((resolve) => {
          resolveDeferred = resolve;
        });
      }
      return Promise.resolve(
        new Response(
          JSON.stringify({ status: 'not_processed', artifacts: [], indices: [], features: [], masks: [], candidates: [] }),
          {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          }
        )
      );
    }) as typeof globalThis.fetch;

    const onToggleCandidatesVisible = vi.fn();
    const onSelectCandidate = vi.fn();
    const onCandidatesUpdated = vi.fn();

    const { rerender } = render(
      <LayerAndFilterPanel
        layers={defaultLayers}
        onToggleLayer={vi.fn()}
        activeClasses={defaultClasses}
        onToggleClass={vi.fn()}
        minConfidence={0.5}
        onChangeMinConfidence={vi.fn()}
        detections={[]}
        hotspots={[]}
        selectedDetectionId={null}
        selectedHotspotId={null}
        onSelectDetection={vi.fn()}
        onSelectHotspot={vi.fn()}
        scenes={[mockScene]}
        activeBasinName="Bay of Bengal"
        candidatesVisible={true}
        onToggleCandidatesVisible={onToggleCandidatesVisible}
        selectedCandidateId={null}
        onSelectCandidate={onSelectCandidate}
        onCandidatesUpdated={onCandidatesUpdated}
      />
    );

    fireEvent.click(screen.getByRole('button', { name: /Scenes \(1\)/i }));
    fireEvent.click(screen.getByRole('button', { name: /Inspect Assets/i }));

    await waitFor(() => {
      expect(screen.getByText('FLOATING MATERIAL CANDIDATES')).toBeTruthy();
    });

    fireEvent.click(screen.getByRole('button', { name: /Analyze Candidates/i }));
    await waitFor(() => {
      expect(screen.getByText(/Confounder rasters missing/i)).toBeTruthy();
    });

    phase = 'succeed';
    fireEvent.click(screen.getByRole('button', { name: /Retry/i }));

    await waitFor(() => {
      expect(screen.getByText(/Extracting connected floating-material candidates/i)).toBeTruthy();
    });

    resolveDeferred!(
      new Response(JSON.stringify(makeCandidatesResponse(sampleCandidates)), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      })
    );

    await waitFor(() => {
      expect(screen.getByText(/2 candidates · 1400 m² \(0\.140 ha\)/i)).toBeTruthy();
    });

    expect(onCandidatesUpdated).toHaveBeenCalledWith(sampleCandidates);
    expect(screen.getByText(DISCLAIMER)).toBeTruthy();

    fireEvent.click(screen.getByRole('button', { name: /Hide Candidates/i }));
    expect(onToggleCandidatesVisible).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole('button', { name: /cand_0001/i }));
    expect(onSelectCandidate).toHaveBeenCalledWith(sampleCandidates[0]);

    rerender(
      <LayerAndFilterPanel
        layers={defaultLayers}
        onToggleLayer={vi.fn()}
        activeClasses={defaultClasses}
        onToggleClass={vi.fn()}
        minConfidence={0.5}
        onChangeMinConfidence={vi.fn()}
        detections={[]}
        hotspots={[]}
        selectedDetectionId={null}
        selectedHotspotId={null}
        onSelectDetection={vi.fn()}
        onSelectHotspot={vi.fn()}
        scenes={[mockScene]}
        activeBasinName="Bay of Bengal"
        candidatesVisible={true}
        onToggleCandidatesVisible={onToggleCandidatesVisible}
        selectedCandidateId="cand_0001"
        onSelectCandidate={onSelectCandidate}
        onCandidatesUpdated={onCandidatesUpdated}
      />
    );

    await waitFor(() => {
      expect(screen.getByText(/Selected: cand_0001/i)).toBeTruthy();
    });
  });

  it('displays empty state when zero floating material candidates match thresholds', async () => {
    globalThis.fetch = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith(`/scenes/${SCENE_ID}/assets`)) {
        return Promise.resolve(
          new Response(JSON.stringify(mockAssets), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          })
        );
      }
      if (url.endsWith(`/scenes/${SCENE_ID}/process-candidates`) && init?.method === 'POST') {
        return Promise.resolve(
          new Response(JSON.stringify(makeCandidatesResponse([])), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          })
        );
      }
      return Promise.resolve(
        new Response(
          JSON.stringify({ status: 'not_processed', artifacts: [], indices: [], features: [], masks: [], candidates: [] }),
          {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          }
        )
      );
    }) as typeof globalThis.fetch;

    render(
      <LayerAndFilterPanel
        layers={defaultLayers}
        onToggleLayer={vi.fn()}
        activeClasses={defaultClasses}
        onToggleClass={vi.fn()}
        minConfidence={0.5}
        onChangeMinConfidence={vi.fn()}
        detections={[]}
        hotspots={[]}
        selectedDetectionId={null}
        selectedHotspotId={null}
        onSelectDetection={vi.fn()}
        onSelectHotspot={vi.fn()}
        scenes={[mockScene]}
        activeBasinName="Bay of Bengal"
      />
    );

    fireEvent.click(screen.getByRole('button', { name: /Scenes \(1\)/i }));
    fireEvent.click(screen.getByRole('button', { name: /Inspect Assets/i }));

    await waitFor(() => {
      expect(screen.getByRole('button', { name: /Analyze Candidates/i })).toBeTruthy();
    });

    fireEvent.click(screen.getByRole('button', { name: /Analyze Candidates/i }));

    await waitFor(() => {
      expect(
        screen.getByText(/No potential floating material candidates met the experimental thresholds\./i)
      ).toBeTruthy();
    });
  });
});
