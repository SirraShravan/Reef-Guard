import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { LayerAndFilterPanel } from './LayerAndFilterPanel';
import type {
  DebrisClass,
  LayerVisibilityState,
  SatelliteSceneItem,
  SceneAssetsResponse,
  SceneConfoundersResponse,
  SceneIndicesResponse,
  SceneStandardIndicesResponse,
  SceneWaterMaskResponse,
} from '../types/coastwise';

const SCENE_ID = 'S2C_MSIL2A_20261213T051221_N0513_R019_T44QLE_20261213T080954';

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
  id: '00000000-0000-0000-0000-000000000404',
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

function makeAssets(allBands: boolean): SceneAssetsResponse {
  const bands = allBands ? ['B02', 'B03', 'B04', 'B08'] : ['B02'];
  return {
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
    available_count: bands.length,
    missing_count: 0,
    invalid_count: 0,
    unsupported_count: 0,
    provenance_note: 'Metadata',
    assets: bands.map((b) => ({
      band: b,
      asset_key: `${b}_10m`,
      status: 'available',
      url: `https://example.com/${b}.jp2`,
      media_type: 'image/jp2',
      title: b,
      roles: ['data'],
      resolution_m: 10,
      validation_message: null,
      download_status: 'completed',
      file_size_bytes: 1024,
      sha256: 'abc',
      downloaded_at_utc: '2026-12-13T06:00:00Z',
      download_error: null,
    })),
  };
}

const completedIndices: SceneIndicesResponse = {
  scene_id: mockScene.id,
  scene_identifier: SCENE_ID,
  status: 'completed',
  is_spectral_indicator_only: true,
  provenance_note: 'Indices',
  reflectance_scaling: null,
  processed_at_utc: '2026-12-13T06:10:00Z',
  error_message: null,
  indices: [],
};

const completedStd: SceneStandardIndicesResponse = {
  scene_id: mockScene.id,
  scene_identifier: SCENE_ID,
  status: 'completed',
  is_spectral_indicator_only: true,
  disclaimer: 'Disclaimer',
  provenance_note: 'Standard',
  reflectance_scaling: null,
  processed_at_utc: '2026-12-13T06:20:00Z',
  error_message: null,
  features: [],
};

const completedWm: SceneWaterMaskResponse = {
  scene_id: mockScene.id,
  scene_identifier: SCENE_ID,
  status: 'completed',
  resampling_method: 'nearest',
  valid_scl_class: 6,
  is_scl_derived_water_mask: true,
  disclaimer: 'Water disclaimer',
  provenance_note: 'Water mask',
  scl_available: true,
  total_pixels: 10000,
  water_pixels: 1500,
  water_pixel_pct: 15.0,
  processed_at_utc: '2026-12-13T06:25:00Z',
  error_message: null,
  artifacts: [],
};

const confoundersSuccess: SceneConfoundersResponse = {
  scene_id: mockScene.id,
  scene_identifier: SCENE_ID,
  algorithm_version: 'confounders-v1.0-experimental',
  status: 'completed',
  is_experimental_indicator_only: true,
  disclaimer:
    'Spectral confounder indicators highlight reflectance patterns potentially associated with vegetation, bright surface features, turbidity, or spectral ambiguity. They are experimental indicators only and cannot independently confirm Sargassum, sea foam, turbidity, or plastic.',
  provenance_note: 'Confounders',
  thresholds: { vegetation_ndvi_flag: 0.2 },
  quality_flag_definitions: { '0': 'Valid clear water' },
  quality_summary: {
    total_pixels: 10000,
    valid_clear_water_pixels: 1200,
    invalid_or_non_water_pixels: 8500,
    cloud_contaminated_pixels: 120,
    shadow_contaminated_pixels: 30,
    ambiguous_water_pixels: 90,
    insufficient_evidence_pixels: 60,
  },
  processed_at_utc: '2026-12-13T06:35:00Z',
  error_message: null,
  artifacts: [
    {
      layer_name: 'VEGETATION_LIKE_INDICATOR',
      label: 'Vegetation-Like Indicator',
      file_name: 'VEGETATION_LIKE_INDICATOR.tif',
      relative_output_path: `${SCENE_ID}/confounders/VEGETATION_LIKE_INDICATOR.tif`,
      dtype: 'float32',
      nodata: -9999,
      width: 100,
      height: 100,
      crs: 'EPSG:32644',
      transform: [10, 0, 300000, 0, -10, 2000000],
      bounds: { left: 300000, bottom: 1999000, right: 301000, top: 2000000 },
      wgs84_bounds: { left: 79.1, bottom: 17.1, right: 80.1, top: 18.1 },
      pixel_resolution: { x: 10, y: 10 },
      valid_pixel_count: 1350,
      excluded_pixel_count: 8650,
      total_pixel_count: 10000,
      valid_pct: 13.5,
      min: 0.0,
      max: 0.9,
      mean: 0.22,
      scientific_note: 'Vegetation-like experimental indicator.',
      file_size_bytes: 20000,
      preview_url: `/api/scenes/${SCENE_ID}/confounders/VEGETATION_LIKE_INDICATOR/preview.png`,
    },
    {
      layer_name: 'BRIGHT_SURFACE_INDICATOR',
      label: 'Bright Surface Indicator',
      file_name: 'BRIGHT_SURFACE_INDICATOR.tif',
      relative_output_path: `${SCENE_ID}/confounders/BRIGHT_SURFACE_INDICATOR.tif`,
      dtype: 'float32',
      nodata: -9999,
      width: 100,
      height: 100,
      crs: 'EPSG:32644',
      transform: [10, 0, 300000, 0, -10, 2000000],
      bounds: { left: 300000, bottom: 1999000, right: 301000, top: 2000000 },
      wgs84_bounds: { left: 79.1, bottom: 17.1, right: 80.1, top: 18.1 },
      pixel_resolution: { x: 10, y: 10 },
      valid_pixel_count: 1350,
      excluded_pixel_count: 8650,
      total_pixel_count: 10000,
      valid_pct: 13.5,
      min: 0.01,
      max: 0.45,
      mean: 0.08,
      scientific_note: 'Bright surface experimental indicator.',
      file_size_bytes: 20000,
      preview_url: `/api/scenes/${SCENE_ID}/confounders/BRIGHT_SURFACE_INDICATOR/preview.png`,
    },
    {
      layer_name: 'TURBIDITY_LIKE_INDICATOR',
      label: 'Turbidity-Like Indicator',
      file_name: 'TURBIDITY_LIKE_INDICATOR.tif',
      relative_output_path: `${SCENE_ID}/confounders/TURBIDITY_LIKE_INDICATOR.tif`,
      dtype: 'float32',
      nodata: -9999,
      width: 100,
      height: 100,
      crs: 'EPSG:32644',
      transform: [10, 0, 300000, 0, -10, 2000000],
      bounds: { left: 300000, bottom: 1999000, right: 301000, top: 2000000 },
      wgs84_bounds: { left: 79.1, bottom: 17.1, right: 80.1, top: 18.1 },
      pixel_resolution: { x: 10, y: 10 },
      valid_pixel_count: 1350,
      excluded_pixel_count: 8650,
      total_pixel_count: 10000,
      valid_pct: 13.5,
      min: 0.0,
      max: 0.78,
      mean: 0.19,
      scientific_note: 'Turbidity-like experimental indicator.',
      file_size_bytes: 20000,
      preview_url: `/api/scenes/${SCENE_ID}/confounders/TURBIDITY_LIKE_INDICATOR/preview.png`,
    },
    {
      layer_name: 'SPECTRAL_AMBIGUITY_INDICATOR',
      label: 'Spectral Ambiguity Indicator',
      file_name: 'SPECTRAL_AMBIGUITY_INDICATOR.tif',
      relative_output_path: `${SCENE_ID}/confounders/SPECTRAL_AMBIGUITY_INDICATOR.tif`,
      dtype: 'float32',
      nodata: -9999,
      width: 100,
      height: 100,
      crs: 'EPSG:32644',
      transform: [10, 0, 300000, 0, -10, 2000000],
      bounds: { left: 300000, bottom: 1999000, right: 301000, top: 2000000 },
      wgs84_bounds: { left: 79.1, bottom: 17.1, right: 80.1, top: 18.1 },
      pixel_resolution: { x: 10, y: 10 },
      valid_pixel_count: 1350,
      excluded_pixel_count: 8650,
      total_pixel_count: 10000,
      valid_pct: 13.5,
      min: 0.0,
      max: 0.65,
      mean: 0.11,
      scientific_note: 'Spectral ambiguity experimental indicator.',
      file_size_bytes: 20000,
      preview_url: `/api/scenes/${SCENE_ID}/confounders/SPECTRAL_AMBIGUITY_INDICATOR/preview.png`,
    },
    {
      layer_name: 'SPECTRAL_QUALITY_FLAGS',
      label: 'Spectral Quality Flags',
      file_name: 'SPECTRAL_QUALITY_FLAGS.tif',
      relative_output_path: `${SCENE_ID}/confounders/SPECTRAL_QUALITY_FLAGS.tif`,
      dtype: 'uint8',
      nodata: 255,
      width: 100,
      height: 100,
      crs: 'EPSG:32644',
      transform: [10, 0, 300000, 0, -10, 2000000],
      bounds: { left: 300000, bottom: 1999000, right: 301000, top: 2000000 },
      wgs84_bounds: { left: 79.1, bottom: 17.1, right: 80.1, top: 18.1 },
      pixel_resolution: { x: 10, y: 10 },
      valid_pixel_count: 1350,
      excluded_pixel_count: 8650,
      total_pixel_count: 10000,
      valid_pct: 13.5,
      min: 0,
      max: 5,
      mean: null,
      scientific_note: 'Categorical quality flags.',
      file_size_bytes: 10000,
      preview_url: `/api/scenes/${SCENE_ID}/confounders/SPECTRAL_QUALITY_FLAGS/preview.png`,
    },
  ],
};

describe('LayerAndFilterPanel SPECTRAL CONFOUNDER ANALYSIS', () => {
  const originalFetch = globalThis.fetch;

  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    cleanup();
    globalThis.fetch = originalFetch;
  });

  it('shows missing-input guidance and disables Analyze Confounders when prerequisites are absent', async () => {
    globalThis.fetch = vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith(`/scenes/${SCENE_ID}/assets`)) {
        return Promise.resolve(
          new Response(JSON.stringify(makeAssets(false)), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          })
        );
      }
      return Promise.resolve(
        new Response(JSON.stringify({ status: 'not_processed', artifacts: [], indices: [], features: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        })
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
      expect(screen.getByText('SPECTRAL CONFOUNDER ANALYSIS')).toBeTruthy();
      expect(
        screen.getByText(/Requires B02\/B03\/B04\/B08, NDVI, Standard FDI, and Water Mask \(SCL class 6\)\./i)
      ).toBeTruthy();
    });
    const btn = screen.getByRole('button', { name: /Analyze Confounders/i }) as HTMLButtonElement;
    expect(btn.disabled).toBe(true);
  });

  it('handles loading/error states, computes confounders, displays quality stats, and toggles layers', async () => {
    let phase: 'fail' | 'succeed' = 'fail';
    const onSelectSpectralOverlay = vi.fn();

    globalThis.fetch = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = init?.method ?? 'GET';
      if (url.endsWith(`/scenes/${SCENE_ID}/assets`) && method === 'GET') {
        return Promise.resolve(
          new Response(JSON.stringify(makeAssets(true)), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          })
        );
      }
      if (url.endsWith(`/scenes/${SCENE_ID}/indices`) && method === 'GET') {
        return Promise.resolve(
          new Response(JSON.stringify(completedIndices), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          })
        );
      }
      if (url.endsWith(`/scenes/${SCENE_ID}/standard-indices`) && method === 'GET') {
        return Promise.resolve(
          new Response(JSON.stringify(completedStd), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          })
        );
      }
      if (url.endsWith(`/scenes/${SCENE_ID}/water-mask`) && method === 'GET') {
        return Promise.resolve(
          new Response(JSON.stringify(completedWm), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          })
        );
      }
      if (url.endsWith(`/scenes/${SCENE_ID}/process-confounders`) && method === 'POST') {
        if (phase === 'fail') {
          return Promise.resolve(
            new Response(JSON.stringify({ detail: 'Water mask grid mismatch' }), {
              status: 422,
              headers: { 'Content-Type': 'application/json' },
            })
          );
        }
        return Promise.resolve(
          new Response(JSON.stringify(confoundersSuccess), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          })
        );
      }
      return Promise.resolve(
        new Response(JSON.stringify({ status: 'not_processed', artifacts: [], indices: [], features: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        })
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
        onSelectSpectralOverlay={onSelectSpectralOverlay}
      />
    );

    fireEvent.click(screen.getByRole('button', { name: /Scenes \(1\)/i }));
    fireEvent.click(screen.getByRole('button', { name: /Inspect Assets/i }));

    await waitFor(() => {
      const btn = screen.getByRole('button', { name: /Analyze Confounders/i }) as HTMLButtonElement;
      expect(btn.disabled).toBe(false);
    });

    fireEvent.click(screen.getByRole('button', { name: /Analyze Confounders/i }));
    await waitFor(() => {
      expect(screen.getByText(/Water mask grid mismatch/i)).toBeTruthy();
    });

    phase = 'succeed';
    fireEvent.click(screen.getByRole('button', { name: /Analyze Confounders/i }));

    await waitFor(() => {
      expect(screen.getByText(/Valid clear water: 1,200/i)).toBeTruthy();
      expect(screen.getByText(/Ambiguous: 90/i)).toBeTruthy();
      expect(screen.getByRole('button', { name: /Vegetation-Like Indicator/i })).toBeTruthy();
      expect(screen.getByRole('button', { name: /Bright Surface Indicator/i })).toBeTruthy();
      expect(screen.getByRole('button', { name: /Turbidity-Like Indicator/i })).toBeTruthy();
      expect(screen.getByRole('button', { name: /Spectral Ambiguity Indicator/i })).toBeTruthy();
      expect(screen.getByRole('button', { name: /Spectral Quality Flags/i })).toBeTruthy();
      expect(
        screen.getByText(/cannot independently confirm Sargassum, sea foam, turbidity, or plastic/i)
      ).toBeTruthy();
    });

    fireEvent.click(screen.getByRole('button', { name: /Spectral Quality Flags/i }));
    expect(onSelectSpectralOverlay).toHaveBeenCalledWith(
      expect.objectContaining({
        indexName: 'SPECTRAL_QUALITY_FLAGS',
        sceneIdentifier: SCENE_ID,
      })
    );
  });
});
