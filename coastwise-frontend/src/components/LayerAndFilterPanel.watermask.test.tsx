import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { LayerAndFilterPanel } from './LayerAndFilterPanel';
import type {
  DebrisClass,
  LayerVisibilityState,
  SatelliteSceneItem,
  SceneAssetsResponse,
  SceneIndicesResponse,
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
  id: '00000000-0000-0000-0000-000000000303',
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
  asset_keys: ['B02_10m', 'SCL_20m'],
};

function makeAssets(hasScl: boolean): SceneAssetsResponse {
  const bands = hasScl ? ['B02', 'SCL'] : ['B02'];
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
      asset_key: b === 'SCL' ? 'SCL_20m' : 'B02_10m',
      status: 'available',
      url: `https://example.com/${b}.jp2`,
      media_type: 'image/jp2',
      title: b,
      roles: ['data'],
      resolution_m: b === 'SCL' ? 20 : 10,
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
  provenance_note: 'Indices ready',
  reflectance_scaling: null,
  processed_at_utc: '2026-12-13T06:10:00Z',
  error_message: null,
  indices: [],
};

const waterMaskSuccess: SceneWaterMaskResponse = {
  scene_id: mockScene.id,
  scene_identifier: SCENE_ID,
  status: 'completed',
  resampling_method: 'nearest',
  valid_scl_class: 6,
  is_scl_derived_water_mask: true,
  disclaimer:
    'Water masking uses Sentinel-2 Scene Classification Layer class 6. It identifies pixels classified as water, including inland water bodies, and does not independently establish marine water or plastic presence.',
  provenance_note: 'SCL class 6 water mask',
  scl_available: true,
  total_pixels: 10000,
  water_pixels: 1200,
  water_pixel_pct: 12.0,
  processed_at_utc: '2026-12-13T06:30:00Z',
  error_message: null,
  artifacts: [
    {
      layer_name: 'WATER_MASK',
      label: 'Water Mask (SCL Class 6)',
      file_name: 'water_mask.tif',
      relative_output_path: `${SCENE_ID}/masks/water_mask.tif`,
      dtype: 'uint8',
      nodata: 255,
      width: 100,
      height: 100,
      crs: 'EPSG:32644',
      transform: [10, 0, 300000, 0, -10, 2000000],
      bounds: { left: 300000, bottom: 1999000, right: 301000, top: 2000000 },
      wgs84_bounds: { left: 79.1, bottom: 17.1, right: 80.1, top: 18.1 },
      pixel_resolution: { x: 10, y: 10 },
      total_pixels: 10000,
      water_pixels: 1200,
      valid_water_pixels: 1200,
      excluded_pixels: 8800,
      valid_pct: 12.0,
      min: null,
      max: null,
      mean: null,
      file_size_bytes: 12000,
      preview_url: `/api/scenes/${SCENE_ID}/water-mask/WATER_MASK/preview.png`,
    },
    {
      layer_name: 'FDI_STANDARD_WATER_MASKED',
      label: 'Standard FDI — Water Masked',
      file_name: 'FDI_STANDARD_WATER_MASKED.tif',
      relative_output_path: `${SCENE_ID}/masks/FDI_STANDARD_WATER_MASKED.tif`,
      dtype: 'float32',
      nodata: -9999,
      width: 100,
      height: 100,
      crs: 'EPSG:32644',
      transform: [10, 0, 300000, 0, -10, 2000000],
      bounds: { left: 300000, bottom: 1999000, right: 301000, top: 2000000 },
      wgs84_bounds: { left: 79.1, bottom: 17.1, right: 80.1, top: 18.1 },
      pixel_resolution: { x: 10, y: 10 },
      total_pixels: 10000,
      water_pixels: 1200,
      valid_water_pixels: 1180,
      excluded_pixels: 8820,
      valid_pct: 11.8,
      min: -0.05,
      max: 0.2,
      mean: 0.02,
      file_size_bytes: 40000,
      preview_url: `/api/scenes/${SCENE_ID}/water-mask/FDI_STANDARD_WATER_MASKED/preview.png`,
    },
    {
      layer_name: 'NDMI_WATER_MASKED',
      label: 'NDMI — Water Masked',
      file_name: 'NDMI_WATER_MASKED.tif',
      relative_output_path: `${SCENE_ID}/masks/NDMI_WATER_MASKED.tif`,
      dtype: 'float32',
      nodata: -9999,
      width: 100,
      height: 100,
      crs: 'EPSG:32644',
      transform: [10, 0, 300000, 0, -10, 2000000],
      bounds: { left: 300000, bottom: 1999000, right: 301000, top: 2000000 },
      wgs84_bounds: { left: 79.1, bottom: 17.1, right: 80.1, top: 18.1 },
      pixel_resolution: { x: 10, y: 10 },
      total_pixels: 10000,
      water_pixels: 1200,
      valid_water_pixels: 1180,
      excluded_pixels: 8820,
      valid_pct: 11.8,
      min: -0.2,
      max: 0.7,
      mean: 0.35,
      file_size_bytes: 40000,
      preview_url: `/api/scenes/${SCENE_ID}/water-mask/NDMI_WATER_MASKED/preview.png`,
    },
    {
      layer_name: 'FDI_EXPERIMENTAL_WATER_MASKED',
      label: 'Experimental FDI — Water Masked',
      file_name: 'FDI_EXPERIMENTAL_WATER_MASKED.tif',
      relative_output_path: `${SCENE_ID}/masks/FDI_EXPERIMENTAL_WATER_MASKED.tif`,
      dtype: 'float32',
      nodata: -9999,
      width: 100,
      height: 100,
      crs: 'EPSG:32644',
      transform: [10, 0, 300000, 0, -10, 2000000],
      bounds: { left: 300000, bottom: 1999000, right: 301000, top: 2000000 },
      wgs84_bounds: { left: 79.1, bottom: 17.1, right: 80.1, top: 18.1 },
      pixel_resolution: { x: 10, y: 10 },
      total_pixels: 10000,
      water_pixels: 1200,
      valid_water_pixels: 1180,
      excluded_pixels: 8820,
      valid_pct: 11.8,
      min: -0.1,
      max: 0.3,
      mean: 0.04,
      file_size_bytes: 40000,
      preview_url: `/api/scenes/${SCENE_ID}/water-mask/FDI_EXPERIMENTAL_WATER_MASKED/preview.png`,
    },
  ],
};

describe('LayerAndFilterPanel WATER-MASKED SPECTRAL PRODUCTS', () => {
  const originalFetch = globalThis.fetch;

  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    cleanup();
    globalThis.fetch = originalFetch;
  });

  it('shows missing SCL_20m notification and disables Generate Water Mask when SCL is absent', async () => {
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
      expect(screen.getByText('WATER-MASKED SPECTRAL PRODUCTS')).toBeTruthy();
      expect(
        screen.getByText(/Missing SCL_20m: download SCL_20m to enable strict SCL class-6 water masking\./i)
      ).toBeTruthy();
    });
    const btn = screen.getByRole('button', { name: /Generate Water Mask/i }) as HTMLButtonElement;
    expect(btn.disabled).toBe(true);
  });

  it('handles error/loading states, generates water-masked products, and toggles overlay visibility', async () => {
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
      if (url.endsWith(`/scenes/${SCENE_ID}/process-water-mask`) && method === 'POST') {
        if (phase === 'fail') {
          return Promise.resolve(
            new Response(JSON.stringify({ detail: 'SCL alignment failed' }), {
              status: 422,
              headers: { 'Content-Type': 'application/json' },
            })
          );
        }
        return Promise.resolve(
          new Response(JSON.stringify(waterMaskSuccess), {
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
      const btn = screen.getByRole('button', { name: /Generate Water Mask/i }) as HTMLButtonElement;
      expect(btn.disabled).toBe(false);
    });

    fireEvent.click(screen.getByRole('button', { name: /Generate Water Mask/i }));
    await waitFor(() => {
      expect(screen.getByText(/SCL alignment failed/i)).toBeTruthy();
    });

    phase = 'succeed';
    fireEvent.click(screen.getByRole('button', { name: /Generate Water Mask/i }));

    await waitFor(() => {
      expect(screen.getByText(/Water pixels: 1,200/i)).toBeTruthy();
      expect(screen.getByText(/Water %: 12\.00%/i)).toBeTruthy();
      expect(screen.getByRole('button', { name: /Water Mask \(SCL Class 6\)/i })).toBeTruthy();
      expect(screen.getByRole('button', { name: /Standard FDI — Water Masked/i })).toBeTruthy();
      expect(screen.getByRole('button', { name: /NDMI — Water Masked/i })).toBeTruthy();
      expect(screen.getByRole('button', { name: /Experimental FDI — Water Masked/i })).toBeTruthy();
      expect(
        screen.getByText(/Water masking uses Sentinel-2 Scene Classification Layer class 6\./i)
      ).toBeTruthy();
    });

    fireEvent.click(screen.getByRole('button', { name: /Standard FDI — Water Masked/i }));
    expect(onSelectSpectralOverlay).toHaveBeenCalledWith(
      expect.objectContaining({
        indexName: 'FDI_STANDARD_WATER_MASKED',
        sceneIdentifier: SCENE_ID,
      })
    );
  });
});
