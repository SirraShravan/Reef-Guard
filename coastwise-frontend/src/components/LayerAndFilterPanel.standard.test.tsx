import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { LayerAndFilterPanel } from './LayerAndFilterPanel';
import type {
  DebrisClass,
  LayerVisibilityState,
  SatelliteSceneItem,
  SceneAlignmentResponse,
  SceneAssetsResponse,
  SceneStandardIndicesResponse,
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
  id: '00000000-0000-0000-0000-000000000202',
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
  asset_keys: ['B02_10m', 'B04_10m', 'B06_20m', 'B08_10m', 'B11_20m'],
};

function makeAssets(allReady: boolean): SceneAssetsResponse {
  const bands = allReady ? ['B02', 'B04', 'B06', 'B08', 'B11'] : ['B02'];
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
      resolution_m: b === 'B06' || b === 'B11' ? 20 : 10,
      validation_message: null,
      download_status: 'completed',
      file_size_bytes: 1024,
      sha256: 'abc',
      downloaded_at_utc: '2026-12-13T06:00:00Z',
      download_error: null,
    })),
  };
}

const completedAlignment: SceneAlignmentResponse = {
  scene_id: mockScene.id,
  scene_identifier: SCENE_ID,
  status: 'completed',
  reference_band: 'B02',
  reference_grid_resolution_m: 10,
  resampling_method: 'bilinear',
  provenance_note: 'Aligned',
  native_resolution_note: 'Effective native resolution remains 20 m.',
  processed_at_utc: '2026-12-13T06:10:00Z',
  error_message: null,
  artifacts: [],
};

const standardSuccess: SceneStandardIndicesResponse = {
  scene_id: mockScene.id,
  scene_identifier: SCENE_ID,
  status: 'completed',
  is_spectral_indicator_only: true,
  disclaimer:
    'Spectral indices identify reflectance patterns associated with floating materials. They cannot independently confirm plastic composition or identify individual plastic objects.',
  provenance_note: 'Standard FDI + NDMI',
  reflectance_scaling: null,
  processed_at_utc: '2026-12-13T06:20:00Z',
  error_message: null,
  features: [
    {
      formula_id: 'FDI_STANDARD',
      label: 'Standard FDI (Biermann et al., 2020)',
      file_name: 'FDI_STANDARD.tif',
      relative_output_path: `${SCENE_ID}/indices/FDI_STANDARD.tif`,
      formula: 'FDI = R_B08 - ...',
      reference_doi: '10.1038/s41598-020-62298-z',
      wavelength_constants_nm: { B04: 665, B06: 740, B08: 842, B11: 1610 },
      input_bands: ['B04', 'B06', 'B08', 'B11'],
      native_band_resolutions_m: { B04: 10, B06: 20, B08: 10, B11: 20 },
      output_resolution_m: 10,
      resampling_method: 'bilinear',
      scientific_note: 'Corrected Biermann et al. 2020 Standard FDI.',
      dtype: 'float32',
      nodata: -9999,
      width: 100,
      height: 100,
      crs: 'EPSG:32644',
      transform: [10, 0, 300000, 0, -10, 2000000],
      bounds: { left: 300000, bottom: 1999000, right: 301000, top: 2000000 },
      wgs84_bounds: { left: 82, bottom: 15, right: 83, top: 16 },
      pixel_resolution: { x: 10, y: 10 },
      valid_pixel_count: 9900,
      invalid_pixel_count: 100,
      total_pixel_count: 10000,
      valid_pixel_pct: 99.0,
      min: -0.1,
      max: 1.2,
      mean: 0.05,
      file_size_bytes: 40000,
      preview_url: `/api/scenes/${SCENE_ID}/standard-indices/FDI_STANDARD/preview.png`,
      processed_at_utc: '2026-12-13T06:20:00Z',
    },
    {
      formula_id: 'NDMI',
      label: 'Normalized Difference Moisture Index (NDMI)',
      file_name: 'NDMI.tif',
      relative_output_path: `${SCENE_ID}/indices/NDMI.tif`,
      formula: 'NDMI = (R_B08 - R_B11) / (R_B08 + R_B11)',
      reference_doi: '10.1016/S0034-4257(96)00067-3',
      wavelength_constants_nm: { B08: 842, B11: 1610 },
      input_bands: ['B08', 'B11'],
      native_band_resolutions_m: { B08: 10, B11: 20 },
      output_resolution_m: 10,
      resampling_method: 'bilinear',
      scientific_note: 'NDMI moisture index.',
      dtype: 'float32',
      nodata: -9999,
      width: 100,
      height: 100,
      crs: 'EPSG:32644',
      transform: [10, 0, 300000, 0, -10, 2000000],
      bounds: { left: 300000, bottom: 1999000, right: 301000, top: 2000000 },
      wgs84_bounds: { left: 82, bottom: 15, right: 83, top: 16 },
      pixel_resolution: { x: 10, y: 10 },
      valid_pixel_count: 9900,
      invalid_pixel_count: 100,
      total_pixel_count: 10000,
      valid_pixel_pct: 99.0,
      min: -0.4,
      max: 0.7,
      mean: 0.2,
      file_size_bytes: 40000,
      preview_url: `/api/scenes/${SCENE_ID}/standard-indices/NDMI/preview.png`,
      processed_at_utc: '2026-12-13T06:20:00Z',
    },
    {
      formula_id: 'FDI_GREEN_RED_EXPERIMENTAL',
      label: 'Experimental Green–Red FDI (10m)',
      file_name: 'FDI.tif',
      relative_output_path: `${SCENE_ID}/FDI.tif`,
      formula: 'R_B08 - ...',
      reference_doi: null,
      wavelength_constants_nm: { B03: 560, B04: 665, B08: 842 },
      input_bands: ['B03', 'B04', 'B08'],
      native_band_resolutions_m: { B03: 10, B04: 10, B08: 10 },
      output_resolution_m: 10,
      resampling_method: 'none',
      scientific_note: 'Experimental Green-Red FDI.',
      dtype: 'float32',
      nodata: -9999,
      width: 100,
      height: 100,
      crs: 'EPSG:32644',
      transform: [10, 0, 300000, 0, -10, 2000000],
      bounds: { left: 300000, bottom: 1999000, right: 301000, top: 2000000 },
      wgs84_bounds: { left: 82, bottom: 15, right: 83, top: 16 },
      pixel_resolution: { x: 10, y: 10 },
      valid_pixel_count: 9900,
      invalid_pixel_count: 100,
      total_pixel_count: 10000,
      valid_pixel_pct: 99.0,
      min: -0.2,
      max: 0.5,
      mean: 0.08,
      file_size_bytes: 40000,
      preview_url: `/api/scenes/${SCENE_ID}/indices/FDI/preview.png`,
      processed_at_utc: '2026-12-13T06:20:00Z',
    },
  ],
};

describe('LayerAndFilterPanel Standard FDI & NDMI controls', () => {
  const originalFetch = globalThis.fetch;

  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    cleanup();
    globalThis.fetch = originalFetch;
  });

  it('shows missing-input notice when B04/B08/alignment are absent', async () => {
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
        new Response(JSON.stringify({ detail: 'Not found' }), { status: 404 })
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
      expect(
        screen.getByText(/Download B04 & B08 and run B06\/B11 alignment first\./i)
      ).toBeTruthy();
    });
    const btn = screen.getByRole('button', { name: /Compute Standard FDI/i }) as HTMLButtonElement;
    expect(btn.disabled).toBe(true);
  });

  it('handles loading/error states, computes Standard FDI & NDMI, and distinguishes Experimental FDI', async () => {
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
      if (url.endsWith(`/scenes/${SCENE_ID}/alignment`) && method === 'GET') {
        return Promise.resolve(
          new Response(JSON.stringify(completedAlignment), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          })
        );
      }
      if (url.endsWith(`/scenes/${SCENE_ID}/process-standard-indices`) && method === 'POST') {
        if (phase === 'fail') {
          return Promise.resolve(
            new Response(JSON.stringify({ detail: 'Aligned B06 raster missing' }), {
              status: 422,
              headers: { 'Content-Type': 'application/json' },
            })
          );
        }
        return Promise.resolve(
          new Response(JSON.stringify(standardSuccess), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          })
        );
      }
      return Promise.resolve(
        new Response(JSON.stringify({ status: 'not_processed', features: [], indices: [], artifacts: [] }), {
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
      const btn = screen.getByRole('button', { name: /Compute Standard FDI/i }) as HTMLButtonElement;
      expect(btn.disabled).toBe(false);
    });

    // Error state
    fireEvent.click(screen.getByRole('button', { name: /Compute Standard FDI/i }));
    await waitFor(() => {
      expect(screen.getByText(/Aligned B06 raster missing/i)).toBeTruthy();
    });

    // Success state
    phase = 'succeed';
    fireEvent.click(screen.getByRole('button', { name: /Compute Standard FDI/i }));

    await waitFor(() => {
      expect(screen.getByRole('button', { name: /^Standard FDI$/i })).toBeTruthy();
      expect(screen.getByRole('button', { name: /^Experimental Green–Red FDI$/i })).toBeTruthy();
      expect(screen.getByRole('button', { name: /^NDMI$/i })).toBeTruthy();
      expect(
        screen.getByText(/Spectral indices identify reflectance patterns associated with floating materials\./i)
      ).toBeTruthy();
    });

    fireEvent.click(screen.getByRole('button', { name: /^Standard FDI$/i }));
    expect(onSelectSpectralOverlay).toHaveBeenCalledWith(
      expect.objectContaining({ indexName: 'FDI_STANDARD', sceneIdentifier: SCENE_ID })
    );
  });
});
