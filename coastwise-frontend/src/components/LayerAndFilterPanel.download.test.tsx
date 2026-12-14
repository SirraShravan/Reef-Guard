import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { LayerAndFilterPanel } from './LayerAndFilterPanel';
import type {
  DebrisClass,
  LayerVisibilityState,
  SatelliteSceneItem,
  SceneAssetsResponse,
} from '../types/coastwise';

const SCENE_ID = 'S2C_MSIL2A_20261213T051221_N0513_R019_T44QNJ_20261213T080954';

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
  id: '00000000-0000-0000-0000-000000000101',
  scene_identifier: SCENE_ID,
  sensor: 'MSI',
  platform: 'Sentinel-2C',
  acquired_at_utc: '2026-12-13T05:12:21Z',
  cloud_cover_pct: 4.2,
  processing_level: 'L2A',
  footprint_geojson: null,
  provider: 'CDSE',
  imagery_downloaded: false,
  is_synthetic: false,
  asset_keys: ['B02_10m'],
};

function makeAssetsResponse(
  downloadStatus: 'not_downloaded' | 'completed' = 'not_downloaded',
  fileSizeBytes: number | null = null
): SceneAssetsResponse {
  return {
    scene_id: mockScene.id,
    scene_identifier: SCENE_ID,
    sensor: 'MSI',
    platform: 'Sentinel-2C',
    collection: 'sentinel-2-l2a',
    provider: 'CDSE',
    acquired_at_utc: '2026-12-13T05:12:21Z',
    cloud_cover_pct: 4.2,
    imagery_downloaded: downloadStatus === 'completed',
    is_synthetic: false,
    validation_status: 'valid',
    available_count: 1,
    missing_count: 0,
    invalid_count: 0,
    unsupported_count: 0,
    provenance_note: 'Metadata only',
    assets: [
      {
        band: 'B02',
        asset_key: 'B02_10m',
        status: 'available',
        url: 'https://catalogue.dataspace.copernicus.eu/example/B02.jp2',
        media_type: 'image/jp2',
        title: 'Band 2 (blue)',
        roles: ['data'],
        resolution_m: 10,
        validation_message: null,
        download_status: downloadStatus,
        file_size_bytes: fileSizeBytes,
        sha256: null,
        downloaded_at_utc: null,
        download_error: null,
      },
    ],
  };
}

describe('LayerAndFilterPanel B02 download interaction', () => {
  const originalFetch = globalThis.fetch;

  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    cleanup();
    globalThis.fetch = originalFetch;
  });

  it('triggers POST download, shows Downloading, handles 503 failure with Retry, and completes on retry', async () => {
    let downloadPhase: 'fail' | 'succeed' = 'fail';
    let currentAssetStatus: 'not_downloaded' | 'completed' = 'not_downloaded';
    let resolvePendingDownload: (value: Response) => void = () => {};

    const fetchMock = vi.fn(
      (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
        const url = String(input);
        const method = init?.method ?? 'GET';

        if (url.endsWith(`/scenes/${SCENE_ID}/assets`) && method === 'GET') {
          return Promise.resolve(
            new Response(
              JSON.stringify(
                makeAssetsResponse(
                  currentAssetStatus,
                  currentAssetStatus === 'completed' ? 12 * 1024 * 1024 : null
                )
              ),
              { status: 200, headers: { 'Content-Type': 'application/json' } }
            )
          );
        }

        if (
          url.endsWith(`/scenes/${SCENE_ID}/assets/B02_10m/download`) &&
          method === 'POST'
        ) {
          if (downloadPhase === 'fail') {
            return Promise.resolve(
              new Response(
                JSON.stringify({
                  detail:
                    'CDSE credentials are not configured. Set CDSE_CLIENT_ID and CDSE_CLIENT_SECRET in backend/.env to enable raster downloads.',
                }),
                { status: 503, headers: { 'Content-Type': 'application/json' } }
              )
            );
          }

          return new Promise<Response>((resolve) => {
            resolvePendingDownload = resolve;
          });
        }

        return Promise.reject(new Error(`Unexpected fetch: ${method} ${url}`));
      }
    );

    globalThis.fetch = fetchMock as typeof globalThis.fetch;
    const onRetryScenes = vi.fn();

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
        onRetryScenes={onRetryScenes}
      />
    );

    // Switch to Scenes tab and open asset inspection
    fireEvent.click(screen.getByRole('button', { name: /Scenes \(1\)/i }));
    fireEvent.click(screen.getByRole('button', { name: /Inspect Assets/i }));

    await waitFor(() => {
      expect(screen.getByRole('button', { name: /Download B02/i })).toBeTruthy();
    });

    // 1. Click Download B02 -> backend returns 503, GET /assets still returns not_downloaded
    fireEvent.click(screen.getByRole('button', { name: /Download B02/i }));

    await waitFor(() => {
      expect(screen.getByText('Download failed')).toBeTruthy();
      expect(
        screen.getByText(/CDSE credentials are not configured/i)
      ).toBeTruthy();
      expect(screen.getByRole('button', { name: /Retry/i })).toBeTruthy();
    });

    const postCalls = fetchMock.mock.calls.filter(
      ([u, opts]) =>
        String(u).endsWith(`/scenes/${SCENE_ID}/assets/B02_10m/download`) &&
        opts?.method === 'POST'
    );
    expect(postCalls).toHaveLength(1);

    // 2. Click Retry -> should immediately show Downloading… while in-flight, then Download completed
    downloadPhase = 'succeed';
    fireEvent.click(screen.getByRole('button', { name: /Retry/i }));

    await waitFor(() => {
      expect(screen.getByText('Downloading…')).toBeTruthy();
    });

    currentAssetStatus = 'completed';
    resolvePendingDownload(
      new Response(
        JSON.stringify({
          scene_id: mockScene.id,
          scene_identifier: SCENE_ID,
          band: 'B02',
          asset_key: 'B02_10m',
          status: 'completed',
          file_size_bytes: 12 * 1024 * 1024,
          sha256: 'abc123',
          downloaded_at_utc: '2026-12-13T11:45:00Z',
          provider: 'CDSE',
          imagery_downloaded: true,
          error_message: null,
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } }
      )
    );

    await waitFor(() => {
      expect(screen.getByText('Download completed (12.0 MB)')).toBeTruthy();
    });
    expect(onRetryScenes).toHaveBeenCalledTimes(1);
  });

  it('shows native 20m B06/B11 and disables alignment until B02, B06, and B11 are downloaded', async () => {
    const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
      const url = String(input);
      const method = init?.method ?? 'GET';
      if (url.endsWith(`/scenes/${SCENE_ID}/assets`) && method === 'GET') {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              ...makeAssetsResponse('not_downloaded'),
              available_count: 3,
              assets: [
                {
                  band: 'B02',
                  asset_key: 'B02_10m',
                  status: 'available',
                  url: 'https://example.com/B02.jp2',
                  media_type: 'image/jp2',
                  title: 'Blue',
                  roles: ['data'],
                  resolution_m: 10,
                  validation_message: null,
                  download_status: 'completed',
                  file_size_bytes: 1,
                  sha256: null,
                  downloaded_at_utc: null,
                  download_error: null,
                },
                {
                  band: 'B06',
                  asset_key: 'B06_20m',
                  status: 'available',
                  url: 'https://example.com/B06.jp2',
                  media_type: 'image/jp2',
                  title: 'Red edge',
                  roles: ['data'],
                  resolution_m: 20,
                  validation_message: null,
                  download_status: 'not_downloaded',
                  file_size_bytes: null,
                  sha256: null,
                  downloaded_at_utc: null,
                  download_error: null,
                },
                {
                  band: 'B11',
                  asset_key: 'B11_20m',
                  status: 'available',
                  url: 'https://example.com/B11.jp2',
                  media_type: 'image/jp2',
                  title: 'SWIR',
                  roles: ['data'],
                  resolution_m: 20,
                  validation_message: null,
                  download_status: 'not_downloaded',
                  file_size_bytes: null,
                  sha256: null,
                  downloaded_at_utc: null,
                  download_error: null,
                },
              ],
            }),
            { status: 200, headers: { 'Content-Type': 'application/json' } }
          )
        );
      }
      return Promise.reject(new Error(`Unexpected fetch: ${method} ${url}`));
    });
    globalThis.fetch = fetchMock as typeof globalThis.fetch;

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
      expect(screen.getByText(/B06 · native 20m/i)).toBeTruthy();
      expect(screen.getByText(/B11 · native 20m/i)).toBeTruthy();
      expect(screen.getByRole('button', { name: /Download B06/i })).toBeTruthy();
      expect(screen.getByRole('button', { name: /Download B11/i })).toBeTruthy();
    });

    const alignBtn = screen.getByRole('button', { name: /Align to B02 grid/i }) as HTMLButtonElement;
    expect(alignBtn.disabled).toBe(true);
  });
});
