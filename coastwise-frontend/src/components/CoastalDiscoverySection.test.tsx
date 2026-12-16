import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { CoastalDiscoverySection } from './CoastalDiscoverySection';

const mockAois = {
  count: 2,
  aois: [
    {
      aoi_id: 'kakinada_coast',
      name: 'Kakinada Coastal Region',
      region: 'Andhra Pradesh',
      basin: 'Bay of Bengal',
      priority: 'high',
      bbox: [82.2, 16.75, 82.65, 17.15],
      offshore_marine_bbox: [82.36, 16.82, 82.65, 17.15],
      estuarine_inland_zones: ['Kakinada Bay'],
      water_regime_notes: 'Separates Kakinada Bay from open Bay of Bengal.',
      intended_research_purpose: 'Coastal outflow monitoring',
      overlapping_aois: [],
      geojson_geometry: {
        type: 'Polygon',
        coordinates: [[[82.2, 16.75], [82.65, 16.75], [82.65, 17.15], [82.2, 17.15], [82.2, 16.75]]],
      },
      offshore_geojson_geometry: {
        type: 'Polygon',
        coordinates: [[[82.36, 16.82], [82.65, 16.82], [82.65, 17.15], [82.36, 17.15], [82.36, 16.82]]],
      },
    },
    {
      aoi_id: 'visakhapatnam_coast',
      name: 'Visakhapatnam Coastal Region',
      region: 'Andhra Pradesh',
      basin: 'Bay of Bengal',
      priority: 'high',
      bbox: [83.15, 17.5, 83.6, 17.85],
      offshore_marine_bbox: [83.32, 17.52, 83.6, 17.8],
      estuarine_inland_zones: ['Visakhapatnam Harbour'],
      water_regime_notes: 'Deep-shelf coastal waters east of 83.32E.',
      intended_research_purpose: 'Shipping-lane monitoring',
      overlapping_aois: [],
      geojson_geometry: {
        type: 'Polygon',
        coordinates: [[[83.15, 17.5], [83.6, 17.5], [83.6, 17.85], [83.15, 17.85], [83.15, 17.5]]],
      },
      offshore_geojson_geometry: {
        type: 'Polygon',
        coordinates: [[[83.32, 17.52], [83.6, 17.52], [83.6, 17.8], [83.32, 17.8], [83.32, 17.52]]],
      },
    },
  ],
};

const mockDatasets = {
  version: '1.0.0',
  notes: 'Registry',
  datasets: [
    {
      dataset_id: 'marida',
      name: 'MARIDA (Marine Debris Archive)',
      official_source: 'https://zenodo.org/records/5151941',
      version: '1.0',
      license: 'CC-BY-4.0 (requires_verification)',
      license_verified: false,
      sensor: 'Sentinel-2 MSI',
      atmospheric_correction: 'ACOLITE',
      spatial_resolution_m: 10,
      bands: ['B02', 'B03', 'B04', 'B08'],
      classes: ['Marine Debris', 'Dense Sargassum'],
      annotation_format: ['GeoTIFF_mask'],
      geographic_coverage: 'Global',
      temporal_coverage: '2015-2021',
      download_status: 'not_downloaded',
      local_path: null,
      sentinel2_compatibility: 'compatible_with_acolite_caveat',
      known_limitations: [],
    },
  ],
};

const mockSearchSuccess = {
  aoi: {
    aoi_id: 'kakinada_coast',
    name: 'Kakinada Coastal Region',
    region: 'Andhra Pradesh',
    basin: 'Bay of Bengal',
    bbox: [82.2, 16.75, 82.65, 17.15],
    offshore_marine_bbox: [82.36, 16.82, 82.65, 17.15],
  },
  date_from: '2026-11-01T00:00:00Z',
  date_to: '2026-12-16T23:59:59Z',
  max_cloud_cover: 25,
  provider: 'CDSE',
  discovered_count: 1,
  inserted_count: 1,
  skipped_count: 0,
  limit: 10,
  offset: 0,
  scenes: [
    {
      id: 'scene-uuid-1',
      scene_identifier: 'S2C_MSIL2A_20261210T050211_N0513_R119_T44QPD_20261210T075744',
      aoi_id: 'kakinada_coast',
      aoi_name: 'Kakinada Coastal Region',
      sensor: 'Sentinel-2 MSI',
      platform: 'Sentinel-2C',
      acquired_at_utc: '2026-12-10T05:02:11Z',
      cloud_cover_pct: 1.88,
      processing_level: 'L2A',
      processing_baseline: '05.13',
      mgrs_tile: 'MGRS-44QPD',
      product_identifier: 'S2C_MSIL2A_20261210T050211_N0513_R119_T44QPD_20261210T075744',
      provider: 'CDSE',
      footprint_geojson: mockAois.aois[0].geojson_geometry,
      available_bands: ['B02', 'B03', 'B04', 'B06', 'B08', 'B11', 'SCL', 'TCI'],
      missing_bands: [],
      band_resolutions: { B02: 10 },
      downloaded_bands: [],
      imagery_downloaded: false,
      suitability: {
        engineering_rank_score: 98.75,
        suitability_tier: 'recommended',
        is_calibrated_suitability_score: false,
        is_engineering_heuristic: true,
        has_meaningful_offshore_coverage: true,
        aoi_intersection_pct: 100,
        offshore_intersection_pct: 100,
        tile_cloud_cover_pct: 1.88,
        required_bands_present: ['B02', 'B03', 'B04', 'B06', 'B08', 'B11', 'SCL'],
        required_bands_missing: [],
        disclaimer: 'Engineering ranking heuristic only',
      },
    },
  ],
};

describe('CoastalDiscoverySection', () => {
  const originalFetch = globalThis.fetch;

  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    cleanup();
    globalThis.fetch = originalFetch;
  });

  it('loads AOIs and dataset registry, handles STAC search error/retry, scene selection, and acquisition', async () => {
    let searchPhase: 'fail' | 'succeed' = 'fail';

    globalThis.fetch = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith('/coastal-aois')) {
        return Promise.resolve(
          new Response(JSON.stringify(mockAois), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          })
        );
      }
      if (url.endsWith('/datasets')) {
        return Promise.resolve(
          new Response(JSON.stringify(mockDatasets), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          })
        );
      }
      if (url.includes('/coastal-scenes/search')) {
        if (searchPhase === 'fail') {
          return Promise.resolve(
            new Response(JSON.stringify({ detail: 'STAC gateway timeout' }), {
              status: 504,
              headers: { 'Content-Type': 'application/json' },
            })
          );
        }
        return Promise.resolve(
          new Response(JSON.stringify(mockSearchSuccess), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          })
        );
      }
      if (url.endsWith('/download') && init?.method === 'POST') {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              scene_id: 'scene-uuid-1',
              scene_identifier: 'S2C_MSIL2A_20261210T050211_N0513_R119_T44QPD_20261210T075744',
              requested_bands: ['B02_10m', 'B03_10m', 'B04_10m', 'B08_10m', 'B06_20m', 'B11_20m', 'SCL_20m'],
              completed_count: 7,
              results: [],
            }),
            { status: 200, headers: { 'Content-Type': 'application/json' } }
          )
        );
      }
      if (url.endsWith('/quality')) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              scene_id: 'scene-uuid-1',
              scene_identifier: 'S2C_MSIL2A_20261210T050211_N0513_R119_T44QPD_20261210T075744',
              tile_cloud_cover_pct: 1.88,
              aoi_id: 'kakinada_coast',
              imagery_downloaded: true,
              cloud_masking: null,
              water_masking: null,
              spectral_confounders: null,
              floating_candidate_extraction: null,
              provenance_note: 'Note',
            }),
            { status: 200, headers: { 'Content-Type': 'application/json' } }
          )
        );
      }
      return Promise.resolve(new Response('{}', { status: 200 }));
    }) as typeof globalThis.fetch;

    const onSelectAoi = vi.fn();
    const onSelectScene = vi.fn();
    const onAcquired = vi.fn();

    render(
      <CoastalDiscoverySection
        onSelectCoastalAoi={onSelectAoi}
        onSelectCoastalScene={onSelectScene}
        onSceneAcquired={onAcquired}
      />
    );

    fireEvent.click(screen.getByRole('button', { name: /COASTAL AOI DISCOVERY & DATASETS/i }));

    await waitFor(() => {
      expect(screen.getByText(/MARIDA \(Marine Debris Archive\)/i)).toBeTruthy();
      expect(screen.getByLabelText(/Coastal Area of Interest/i)).toBeTruthy();
    });

    fireEvent.change(screen.getByLabelText(/Coastal Area of Interest/i), {
      target: { value: 'visakhapatnam_coast' },
    });
    expect(onSelectAoi).toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: /Search Coastal Scenes/i }));
    await waitFor(() => {
      expect(screen.getByText(/STAC gateway timeout/i)).toBeTruthy();
    });

    searchPhase = 'succeed';
    fireEvent.click(screen.getByRole('button', { name: /Retry/i }));

    await waitFor(() => {
      expect(
        screen.getByText(/S2C_MSIL2A_20261210T050211_N0513_R119_T44QPD_20261210T075744/i)
      ).toBeTruthy();
      expect(screen.getByText(/Heuristic 98\.8 \(recommended\)/i)).toBeTruthy();
    });

    fireEvent.click(
      screen.getByRole('button', {
        name: /S2C_MSIL2A_20261210T050211_N0513_R119_T44QPD_20261210T075744/i,
      })
    );
    expect(onSelectScene).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole('button', { name: /Acquire 7 Bands/i }));
    await waitFor(() => {
      expect(screen.getByText(/Downloaded 7\/7 bands/i)).toBeTruthy();
    });
    expect(onAcquired).toHaveBeenCalledTimes(1);
  });

  it('shows empty state when zero coastal scenes match search', async () => {
    globalThis.fetch = vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith('/coastal-aois')) {
        return Promise.resolve(new Response(JSON.stringify(mockAois), { status: 200 }));
      }
      if (url.endsWith('/datasets')) {
        return Promise.resolve(new Response(JSON.stringify(mockDatasets), { status: 200 }));
      }
      if (url.includes('/coastal-scenes/search')) {
        return Promise.resolve(
          new Response(JSON.stringify({ ...mockSearchSuccess, discovered_count: 0, scenes: [] }), {
            status: 200,
          })
        );
      }
      return Promise.resolve(new Response('{}', { status: 200 }));
    }) as typeof globalThis.fetch;

    render(<CoastalDiscoverySection />);
    fireEvent.click(screen.getByRole('button', { name: /COASTAL AOI DISCOVERY & DATASETS/i }));

    await waitFor(() => {
      expect(screen.getByRole('button', { name: /Search Coastal Scenes/i })).toBeTruthy();
    });

    fireEvent.click(screen.getByRole('button', { name: /Search Coastal Scenes/i }));
    await waitFor(() => {
      expect(
        screen.getByText(/No coastal Sentinel-2 scenes matched the AOI and cloud filter\./i)
      ).toBeTruthy();
    });
  });
});
