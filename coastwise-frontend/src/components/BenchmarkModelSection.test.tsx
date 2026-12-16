import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { BenchmarkModelSection } from './BenchmarkModelSection';

const mockBenchmarks = {
  version: '1.0.0',
  taxonomy_version: '3.7.0',
  normalized_classes: {},
  datasets: [
    {
      dataset_id: 'marida',
      name: 'MARIDA (Marine Debris Archive)',
      official_source: 'https://zenodo.org/records/5151941',
      version: '1.0',
      license: 'cc-by-4.0',
      license_verified: true,
      sensor: 'Sentinel-2 MSI',
      atmospheric_correction: 'ACOLITE',
      spatial_resolution_m: 10,
      bands: ['B02', 'B03', 'B04', 'B08'],
      classes: ['Marine Debris', 'Dense Sargassum'],
      geographic_coverage: 'Global coastal hotspots (63 scenes)',
      temporal_coverage: '2015-2021',
      download_status: 'verified_local',
      acquired_locally: true,
      sentinel2_compatibility: 'compatible_with_acolite_caveat',
      known_limitations: [],
    },
  ],
};

const mockModels = {
  xgboost_available: true,
  jobs: {},
  models: [
    {
      model_id: 'random_forest_marida_20261216T090000Z',
      model_type: 'random_forest',
      dataset_id: 'marida',
      random_seed: 42,
      feature_schema_version: '3.7.0',
      taxonomy_version: '3.7.0',
      harmonization_version: '3.7.0',
      training_sample_count: 15000,
      evaluation_sample_count: 5000,
      training_duration_seconds: 1.8,
      trained_at_utc: '2026-12-16T09:00:00Z',
      split_metadata: {
        independent_geographic_test_achieved: false,
      },
      feature_importance: [{ feature: 'FDI_STANDARD', importance: 0.25 }],
      evaluation: {
        sample_count: 5000,
        accuracy: 0.88,
        balanced_accuracy: 0.79,
        macro_precision: 0.81,
        macro_recall: 0.79,
        macro_f1: 0.80,
        weighted_f1: 0.87,
        roc_auc_ovr: 0.91,
        roc_auc_note: 'Computed via multiclass OvR.',
        labels: ['plastic_like_debris', 'water_background'],
        confusion_matrix: [[100, 10], [20, 870]],
        per_class: {
          plastic_like_debris: {
            class_id: 0,
            precision: 0.83,
            recall: 0.91,
            f1: 0.87,
            iou: 0.77,
            support: 110,
          },
        },
        calibration: {
          is_calibrated: false,
          expected_calibration_error: 0.06,
          note: 'Uncalibrated',
        },
        baselines: {
          majority_class: { accuracy: 0.7, balanced_accuracy: 0.5, macro_f1: 0.41 },
          spectral_threshold: { accuracy: 0.75, balanced_accuracy: 0.62, macro_f1: 0.54 },
        },
      },
      known_limitations: ['Sentinel-2 10m/20m resolution cannot identify individual plastic objects.'],
    },
  ],
};

describe('BenchmarkModelSection', () => {
  const originalFetch = globalThis.fetch;

  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    cleanup();
    globalThis.fetch = originalFetch;
  });

  it('handles API error + retry, loads benchmarks and renders model comparison metrics', async () => {
    let phase: 'fail' | 'succeed' = 'fail';

    globalThis.fetch = vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (phase === 'fail') {
        return Promise.resolve(
          new Response(JSON.stringify({ detail: 'Benchmark service unavailable' }), {
            status: 503,
            headers: { 'Content-Type': 'application/json' },
          })
        );
      }
      if (url.endsWith('/benchmarks')) {
        return Promise.resolve(new Response(JSON.stringify(mockBenchmarks), { status: 200 }));
      }
      if (url.endsWith('/benchmarks/marida/quality')) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              benchmark_id: 'marida',
              status: 'verified_local_dataset',
              independent_geographic_test_achieved: false,
              note: 'Official MARIDA scene-level splits used.',
              splits: {},
            }),
            { status: 200 }
          )
        );
      }
      if (url.endsWith('/models')) {
        return Promise.resolve(new Response(JSON.stringify(mockModels), { status: 200 }));
      }
      if (url.endsWith('/generalization')) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              model_id: mockModels.models[0].model_id,
              geographic: null,
              cross_domain: null,
              calibration: {
                model_id: mockModels.models[0].model_id,
                calibration_method: 'sigmoid',
                is_calibrated: true,
                geographic_holdout_metrics: {
                  before: { ece: 0.0971, brier_score: 0.3005, multiclass_log_loss: 0.5636, accuracy: 0.7959, macro_f1: 0.7197 },
                  after: { ece: 0.049, brier_score: 0.2958, multiclass_log_loss: 0.5428, accuracy: 0.8076, macro_f1: 0.7542 },
                },
              },
            }),
            { status: 200 }
          )
        );
      }
      if (url.endsWith('/predictions')) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              scene_id: 'sid',
              scene_identifier: 'S2C_MSIL2A_20261210T050211_N0513_R119_T44QPD_20261210T075744',
              count: 1,
              predictions: [
                {
                  prediction_id: 'pred_xgb_1',
                  scene_id: 'sid',
                  scene_identifier: 'S2C_MSIL2A_20261210T050211_N0513_R119_T44QPD_20261210T075744',
                  model_id: mockModels.models[0].model_id,
                  model_type: 'xgboost',
                  status: 'completed',
                  is_experimental_model_output: true,
                  is_confirmed_detection: false,
                  requires_human_verification: true,
                  calibration_status: 'CALIBRATED (sigmoid)',
                  domain_status: 'CROSS_PROCESSOR_SEN2COR_VS_ACOLITE',
                  feature_schema_version: '3.7.0',
                  taxonomy_version: '3.7.0',
                  water_pixels_evaluated: 1000,
                  accepted_pixels: 950,
                  abstained_pixels: 50,
                  coverage: 0.95,
                  abstention_rate: 0.05,
                  state_counts: { potential_debris_like: 5, natural_floating_material: 10, environmental_lookalike: 935 },
                  wgs84_bounds: { left: 82.0, bottom: 16.5, right: 83.0, top: 17.5 },
                  preview_url: '/api/scenes/T44QPD/predictions/pred_xgb_1/preview.png',
                  processing_duration_seconds: 12.0,
                  created_at_utc: '2026-12-16T18:40:00Z',
                  disclaimer: 'EXPERIMENTAL MODEL OUTPUT',
                },
              ],
            }),
            { status: 200 }
          )
        );
      }
      return Promise.resolve(new Response('{}', { status: 200 }));
    }) as typeof globalThis.fetch;

    const onSelectOverlay = vi.fn();
    render(<BenchmarkModelSection onSelectSpectralOverlay={onSelectOverlay} />);
    fireEvent.click(screen.getByRole('button', { name: /BENCHMARK & MODEL INTELLIGENCE/i }));

    await waitFor(() => {
      expect(screen.getByText(/Benchmark service unavailable/i)).toBeTruthy();
    });

    phase = 'succeed';
    fireEvent.click(screen.getByRole('button', { name: /Retry/i }));

    await waitFor(() => {
      expect(screen.getByText(/MARIDA \(Marine Debris Archive\)/i)).toBeTruthy();
      expect(screen.getByText(/Macro F1: 0\.8000/i)).toBeTruthy();
      expect(screen.getByText(/Uncalibrated raw probabilities/i)).toBeTruthy();
      expect(screen.getByText(/Holdout ECE: 0\.0971/i)).toBeTruthy();
      expect(screen.getByText(/EXPERIMENTAL MODEL OUTPUT/i)).toBeTruthy();
    });

    fireEvent.click(screen.getByRole('button', { name: /xgboost · 95\.0% cov/i }));
    expect(onSelectOverlay).toHaveBeenCalledTimes(1);
  });

  it('shows empty state when no trained models exist', async () => {
    globalThis.fetch = vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith('/benchmarks')) {
        return Promise.resolve(new Response(JSON.stringify({ ...mockBenchmarks, datasets: [] }), { status: 200 }));
      }
      if (url.endsWith('/models')) {
        return Promise.resolve(
          new Response(JSON.stringify({ xgboost_available: true, jobs: {}, models: [] }), {
            status: 200,
          })
        );
      }
      return Promise.resolve(new Response('{}', { status: 200 }));
    }) as typeof globalThis.fetch;

    render(<BenchmarkModelSection />);
    fireEvent.click(screen.getByRole('button', { name: /BENCHMARK & MODEL INTELLIGENCE/i }));

    await waitFor(() => {
      expect(screen.getByText(/No trained baseline models available yet\./i)).toBeTruthy();
    });
  });
});
