export interface BenchmarkDatasetSummary {
  dataset_id: string;
  name: string;
  official_source: string;
  version: string;
  license: string;
  license_verified: boolean;
  sensor: string;
  atmospheric_correction: string;
  spatial_resolution_m: number;
  bands: string[];
  classes: string[];
  geographic_coverage: string;
  temporal_coverage: string;
  download_status: string;
  acquired_locally: boolean;
  sentinel2_compatibility: string;
  known_limitations: string[];
}

export interface BenchmarkListResponse {
  version: string;
  taxonomy_version: string;
  normalized_classes: Record<string, { name: string; label: string }>;
  datasets: BenchmarkDatasetSummary[];
}

export interface BenchmarkQualityResponse {
  benchmark_id: string;
  status: string;
  domain_id?: string;
  scene_leakage_detected?: boolean;
  independent_geographic_test_achieved?: boolean;
  note: string;
  splits: Record<
    string,
    {
      patches_sampled: number;
      scene_count: number;
      mgrs_regions: string[];
      pixel_count: number;
      unmapped_or_excluded_pixels: number;
      class_distribution: Record<string, number>;
    }
  >;
}

export interface ModelPerClassMetric {
  class_id: number;
  precision: number;
  recall: number;
  f1: number;
  iou: number;
  support: number;
}

export interface ModelEvaluationSummary {
  sample_count: number;
  accuracy: number;
  balanced_accuracy: number;
  macro_precision: number;
  macro_recall: number;
  macro_f1: number;
  weighted_f1: number;
  roc_auc_ovr: number | null;
  roc_auc_note: string;
  labels: string[];
  confusion_matrix: number[][];
  per_class: Record<string, ModelPerClassMetric>;
  calibration?: {
    is_calibrated: boolean;
    expected_calibration_error: number;
    note: string;
  };
  baselines?: {
    majority_class?: {
      accuracy: number;
      balanced_accuracy: number;
      macro_f1: number;
    };
    spectral_threshold?: {
      accuracy: number;
      balanced_accuracy: number;
      macro_f1: number;
    };
  };
}

export interface TrainedModelSummary {
  model_id: string;
  model_type: 'random_forest' | 'xgboost';
  dataset_id: string;
  random_seed: number;
  feature_schema_version: string;
  taxonomy_version: string;
  harmonization_version: string;
  training_sample_count: number;
  evaluation_sample_count: number;
  training_duration_seconds: number;
  trained_at_utc: string;
  split_metadata: {
    train_scenes?: string[];
    eval_scenes?: string[];
    train_mgrs_regions?: string[];
    eval_mgrs_regions?: string[];
    scene_leakage_detected?: boolean;
    independent_geographic_test_achieved?: boolean;
    note?: string;
  };
  feature_importance: Array<{ feature: string; importance: number }>;
  evaluation: ModelEvaluationSummary;
  known_limitations: string[];
}

export interface ModelsListResponse {
  xgboost_available: boolean;
  jobs: Record<string, { status: string; model_id?: string; error?: string }>;
  models: TrainedModelSummary[];
}

export interface CalibrationReport {
  model_id: string;
  calibration_method?: string;
  is_calibrated: boolean;
  calibration_split?: {
    dataset_id: string;
    sample_count: number;
    disjoint_from_train_scenes: boolean;
    disjoint_from_test_mgrs: boolean;
  };
  geographic_holdout_metrics?: {
    before: { ece: number; brier_score: number; multiclass_log_loss: number | null; accuracy: number; macro_f1: number };
    after: { ece: number; brier_score: number; multiclass_log_loss: number | null; accuracy: number; macro_f1: number };
  };
  caveat?: string;
}

export interface GeneralizationResponse {
  model_id: string;
  geographic: {
    per_mgrs_region: Record<
      string,
      { sample_count: number; scene_count: number; accuracy: number; balanced_accuracy: number; macro_f1: number }
    >;
  } | null;
  cross_domain: {
    mados_cross_dataset_status: string;
    sen2cor_vs_acolite: {
      available: boolean;
      scene_id?: string;
      sampled_water_pixels?: number;
      mean_max_probability?: number;
      abstention_rate_055?: number;
    };
  } | null;
  calibration: CalibrationReport | null;
}

export interface ScenePredictionSummary {
  prediction_id: string;
  scene_id: string;
  scene_identifier: string;
  model_id: string;
  model_type: string;
  status: string;
  is_experimental_model_output: boolean;
  is_confirmed_detection: boolean;
  requires_human_verification: boolean;
  calibration_status: string;
  domain_status: string;
  feature_schema_version: string;
  taxonomy_version: string;
  water_pixels_evaluated: number;
  accepted_pixels: number;
  abstained_pixels: number;
  coverage: number;
  abstention_rate: number;
  state_counts: Record<string, number>;
  wgs84_bounds: { left: number; bottom: number; right: number; top: number };
  preview_url: string;
  processing_duration_seconds: number;
  created_at_utc: string;
  disclaimer: string;
}

export interface ScenePredictionsListResponse {
  scene_id: string;
  scene_identifier: string;
  count: number;
  predictions: ScenePredictionSummary[];
}
