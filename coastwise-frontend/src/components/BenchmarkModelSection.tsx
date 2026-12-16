import React, { useState } from 'react';
import { BarChart3, ChevronDown, ChevronRight, Cpu, Eye, EyeOff, Loader2, ShieldAlert } from 'lucide-react';
import { benchmarkService } from '../services/benchmarkService';
import type { ActiveSpectralOverlay } from '../types/coastwise';
import type {
  BenchmarkDatasetSummary,
  BenchmarkQualityResponse,
  GeneralizationResponse,
  ScenePredictionSummary,
  TrainedModelSummary,
} from '../types/benchmark';

const DEFAULT_COASTAL_SCENE = 'S2C_MSIL2A_20261210T050211_N0513_R119_T44QPD_20261210T075744';

interface BenchmarkModelSectionProps {
  activeSpectralOverlay?: ActiveSpectralOverlay | null;
  onSelectSpectralOverlay?: (overlay: ActiveSpectralOverlay | null) => void;
}

export const BenchmarkModelSection: React.FC<BenchmarkModelSectionProps> = ({
  activeSpectralOverlay = null,
  onSelectSpectralOverlay,
}) => {
  const [expanded, setExpanded] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [datasets, setDatasets] = useState<BenchmarkDatasetSummary[]>([]);
  const [quality, setQuality] = useState<BenchmarkQualityResponse | null>(null);
  const [models, setModels] = useState<TrainedModelSummary[]>([]);
  const [xgbAvailable, setXgbAvailable] = useState(false);
  const [selectedModelId, setSelectedModelId] = useState<string | null>(null);
  const [generalization, setGeneralization] = useState<GeneralizationResponse | null>(null);
  const [predictions, setPredictions] = useState<ScenePredictionSummary[]>([]);
  const [selectedPredictionId, setSelectedPredictionId] = useState<string | null>(null);
  const [inferenceBusy, setInferenceBusy] = useState(false);
  const [trainingMsg, setTrainingMsg] = useState<string | null>(null);
  const [trainingBusy, setTrainingBusy] = useState(false);

  const loadData = async () => {
    setLoading(true);
    setError(null);
    try {
      const [bRes, mRes] = await Promise.all([
        benchmarkService.listBenchmarks(),
        benchmarkService.listModels(),
      ]);
      setDatasets(bRes.datasets);
      setModels(mRes.models);
      setXgbAvailable(mRes.xgboost_available);
      if (mRes.models.length > 0 && !selectedModelId) {
        const firstId = mRes.models[0].model_id;
        setSelectedModelId(firstId);
        try {
          const genRes = await benchmarkService.getModelGeneralization(firstId);
          setGeneralization(genRes);
        } catch {
          // Optional generalization fetch
        }
      }
      try {
        const predRes = await benchmarkService.listScenePredictions(DEFAULT_COASTAL_SCENE);
        const list = Array.isArray(predRes.predictions) ? predRes.predictions : [];
        setPredictions(list);
        if (list.length > 0) {
          setSelectedPredictionId(list[0].prediction_id);
        }
      } catch {
        // Optional coastal predictions fetch
      }
      const marida = bRes.datasets.find((d) => d.dataset_id === 'marida');
      if (marida?.acquired_locally) {
        try {
          const qRes = await benchmarkService.getBenchmarkQuality('marida');
          setQuality(qRes);
        } catch {
          // Optional quality fetch
        }
      }
    } catch (err: unknown) {
      setError(
        err instanceof Error ? err.message : 'Failed to load benchmark & model intelligence.'
      );
    } finally {
      setLoading(false);
    }
  };

  const handleToggleExpand = () => {
    const next = !expanded;
    setExpanded(next);
    if (next && datasets.length === 0 && !loading) {
      void loadData();
    }
  };

  const handleTrain = async (modelType: 'random_forest' | 'xgboost') => {
    setTrainingBusy(true);
    setTrainingMsg(null);
    setError(null);
    try {
      const res = await benchmarkService.trainModel({
        benchmark_id: 'marida',
        model_type: modelType,
      });
      setTrainingMsg(`Queued ${res.job_key} (${res.status})`);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : `Failed to start ${modelType} training.`);
    } finally {
      setTrainingBusy(false);
    }
  };

  const handleSelectModel = async (mid: string) => {
    setSelectedModelId(mid);
    try {
      const genRes = await benchmarkService.getModelGeneralization(mid);
      setGeneralization(genRes);
    } catch {
      setGeneralization(null);
    }
  };

  const handleRunCoastalInference = async () => {
    const targetModel = activeModel?.model_id;
    if (!targetModel || inferenceBusy) return;
    setInferenceBusy(true);
    setError(null);
    try {
      const res = await benchmarkService.predictScene(DEFAULT_COASTAL_SCENE, {
        model_id: targetModel,
        use_calibrated: targetModel.includes('xgboost'),
      });
      setTrainingMsg(`Coastal inference ${res.status} for ${res.model_id}`);
      const predRes = await benchmarkService.listScenePredictions(DEFAULT_COASTAL_SCENE);
      setPredictions(Array.isArray(predRes.predictions) ? predRes.predictions : []);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Failed to queue coastal inference.');
    } finally {
      setInferenceBusy(false);
    }
  };

  const activeModel =
    models.find((m) => m.model_id === selectedModelId) ?? models[0] ?? null;
  const predictionList = Array.isArray(predictions) ? predictions : [];
  const activePrediction =
    predictionList.find((p) => p.prediction_id === selectedPredictionId) ?? predictionList[0] ?? null;

  return (
    <div
      style={{
        borderRadius: 7,
        border: '1px solid rgba(167, 139, 250, 0.32)',
        background: 'rgba(13, 18, 36, 0.78)',
        padding: '6px 8px',
        display: 'flex',
        flexDirection: 'column',
        gap: 6,
      }}
    >
      <button
        type="button"
        onClick={handleToggleExpand}
        className="mono"
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          background: 'transparent',
          border: 'none',
          color: '#c4b5fd',
          fontSize: 9.8,
          fontWeight: 700,
          letterSpacing: '0.04em',
          cursor: 'pointer',
          padding: 0,
        }}
      >
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
          <Cpu size={12} />
          BENCHMARK & MODEL INTELLIGENCE
        </span>
        {expanded ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
      </button>

      {expanded && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 7 }}>
          {loading && (
            <div className="mono" style={{ display: 'flex', alignItems: 'center', gap: 5, fontSize: 8.8, color: '#ddd6fe' }}>
              <Loader2 size={10} className="cw-spin" />
              Loading benchmark datasets & baseline models...
            </div>
          )}

          {error && (
            <div
              className="mono"
              style={{
                padding: '4px 6px',
                borderRadius: 4,
                border: '1px solid rgba(239, 68, 68, 0.4)',
                background: 'rgba(239, 68, 68, 0.1)',
                color: '#fca5a5',
                fontSize: 8.5,
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
              }}
            >
              <span>{error}</span>
              <button
                type="button"
                onClick={() => void loadData()}
                className="mono"
                style={{
                  background: 'transparent',
                  border: '1px solid rgba(252, 165, 165, 0.4)',
                  color: '#fecaca',
                  fontSize: 8.1,
                  borderRadius: 3,
                  padding: '1px 5px',
                  cursor: 'pointer',
                }}
              >
                Retry
              </button>
            </div>
          )}

          {/* Dataset Overview */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
            <div className="mono" style={{ fontSize: 8.7, fontWeight: 700, color: '#a78bfa' }}>
              DATASET OVERVIEW ({datasets.length})
            </div>
            {datasets.map((ds) => (
              <div
                key={ds.dataset_id}
                className="mono"
                style={{
                  padding: '4px 6px',
                  borderRadius: 4,
                  border: '1px solid rgba(167, 139, 250, 0.2)',
                  background: 'rgba(15, 23, 42, 0.55)',
                  fontSize: 8.2,
                  color: 'var(--text-secondary)',
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', color: '#ede9fe', fontWeight: 700 }}>
                  <span>{ds.name}</span>
                  <span>{ds.acquired_locally ? 'verified local' : ds.download_status}</span>
                </div>
                <div>
                  v{ds.version} · {ds.sensor} · {ds.license}
                </div>
                <div>{ds.geographic_coverage}</div>
              </div>
            ))}
          </div>

          {/* Dataset Quality */}
          {quality && (
            <div
              className="mono"
              style={{
                padding: '5px 6px',
                borderRadius: 4,
                border: '1px solid rgba(56, 189, 248, 0.25)',
                background: 'rgba(15, 23, 42, 0.6)',
                fontSize: 8.2,
                color: '#bae6fd',
              }}
            >
              <div style={{ fontWeight: 700 }}>
                QUALITY ({quality.benchmark_id}) · Geo-Independent:{' '}
                {String(quality.independent_geographic_test_achieved ?? false)}
              </div>
              <div style={{ color: 'var(--text-muted)', marginTop: 2 }}>{quality.note}</div>
            </div>
          )}

          {/* Train Actions */}
          <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
            <button
              type="button"
              disabled={trainingBusy}
              onClick={() => void handleTrain('random_forest')}
              className="mono"
              style={{
                padding: '3px 7px',
                borderRadius: 4,
                border: '1px solid rgba(167, 139, 250, 0.5)',
                background: 'rgba(139, 92, 246, 0.16)',
                color: '#ddd6fe',
                fontSize: 8.3,
                cursor: trainingBusy ? 'wait' : 'pointer',
              }}
            >
              Train Random Forest
            </button>
            <button
              type="button"
              disabled={trainingBusy || !xgbAvailable}
              onClick={() => void handleTrain('xgboost')}
              className="mono"
              style={{
                padding: '3px 7px',
                borderRadius: 4,
                border: '1px solid rgba(45, 212, 191, 0.45)',
                background: 'rgba(20, 184, 166, 0.14)',
                color: xgbAvailable ? '#5eead4' : 'var(--text-muted)',
                fontSize: 8.3,
                cursor: trainingBusy || !xgbAvailable ? 'not-allowed' : 'pointer',
              }}
            >
              Train XGBoost
            </button>
          </div>
          {trainingMsg && (
            <div className="mono" style={{ fontSize: 8.2, color: '#5eead4' }}>
              {trainingMsg}
            </div>
          )}

          {/* Model Comparison & Evaluation */}
          {models.length === 0 ? (
            <div
              className="mono"
              style={{
                padding: '6px',
                borderRadius: 4,
                border: '1px dashed var(--border-medium)',
                fontSize: 8.5,
                color: 'var(--text-muted)',
                textAlign: 'center',
              }}
            >
              No trained baseline models available yet.
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
              <div
                className="mono"
                style={{ display: 'flex', alignItems: 'center', gap: 5, fontSize: 8.7, fontWeight: 700, color: '#2dd4bf' }}
              >
                <BarChart3 size={11} />
                MODEL COMPARISON ({models.length})
              </div>
              <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
                {models.map((m) => {
                  const sel = m.model_id === activeModel?.model_id;
                  return (
                    <button
                      key={m.model_id}
                      type="button"
                      onClick={() => void handleSelectModel(m.model_id)}
                      className="mono"
                      style={{
                        padding: '2px 6px',
                        borderRadius: 4,
                        fontSize: 8.2,
                        cursor: 'pointer',
                        border: sel
                          ? '1px solid rgba(45, 212, 191, 0.8)'
                          : '1px solid rgba(148, 163, 184, 0.28)',
                        background: sel ? 'rgba(20, 184, 166, 0.2)' : 'rgba(15, 23, 42, 0.6)',
                        color: sel ? '#ccfbf1' : 'var(--text-secondary)',
                      }}
                    >
                      {m.model_type} ({m.evaluation.macro_f1.toFixed(3)} F1)
                    </button>
                  );
                })}
              </div>

              {activeModel && (
                <div
                  className="mono"
                  style={{
                    padding: '6px',
                    borderRadius: 4,
                    border: '1px solid rgba(45, 212, 191, 0.3)',
                    background: 'rgba(15, 23, 42, 0.7)',
                    fontSize: 8.2,
                    color: 'var(--text-primary)',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: 3,
                  }}
                >
                  <div style={{ fontWeight: 700, color: '#5eead4' }}>
                    {activeModel.model_id}
                  </div>
                  <div>
                    Macro F1: {activeModel.evaluation.macro_f1.toFixed(4)} · Balanced Acc:{' '}
                    {activeModel.evaluation.balanced_accuracy.toFixed(4)} · Weighted F1:{' '}
                    {activeModel.evaluation.weighted_f1.toFixed(4)}
                  </div>
                  {activeModel.evaluation.baselines?.majority_class && (
                    <div style={{ color: 'var(--text-secondary)' }}>
                      Majority Baseline F1:{' '}
                      {activeModel.evaluation.baselines.majority_class.macro_f1.toFixed(4)} ·
                      Spectral Threshold F1:{' '}
                      {activeModel.evaluation.baselines.spectral_threshold?.macro_f1.toFixed(4) ?? 'n/a'}
                    </div>
                  )}
                  <div style={{ color: '#bae6fd' }}>
                    Schema v{activeModel.feature_schema_version} · Taxonomy v
                    {activeModel.taxonomy_version} · Geo-Independent:{' '}
                    {String(activeModel.split_metadata.independent_geographic_test_achieved ?? false)}
                  </div>
                  <div style={{ color: '#fde68a' }}>
                    Calibration:{' '}
                    {activeModel.evaluation.calibration?.is_calibrated
                      ? 'Calibrated'
                      : 'Uncalibrated raw probabilities'}
                  </div>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
                    {Object.entries(activeModel.evaluation.per_class).map(([cname, st]) => (
                      <span key={cname} style={{ color: 'var(--text-secondary)' }}>
                        {cname}: P {st.precision.toFixed(2)} · R {st.recall.toFixed(2)} · F1{' '}
                        {st.f1.toFixed(2)} (n={st.support})
                      </span>
                    ))}
                  </div>
                  <div style={{ display: 'flex', alignItems: 'flex-start', gap: 4, color: 'var(--text-muted)', marginTop: 2 }}>
                    <ShieldAlert size={10} style={{ flexShrink: 0, marginTop: 1 }} />
                    <span>{activeModel.known_limitations[0]}</span>
                  </div>
                </div>
              )}

              {generalization?.calibration?.geographic_holdout_metrics && (
                <div
                  className="mono"
                  style={{
                    padding: '5px 6px',
                    borderRadius: 4,
                    border: '1px solid rgba(56, 189, 248, 0.25)',
                    background: 'rgba(15, 23, 42, 0.65)',
                    fontSize: 8.1,
                    color: '#bae6fd',
                  }}
                >
                  <div style={{ fontWeight: 700 }}>
                    CALIBRATION ({generalization.calibration.calibration_method ?? 'raw'})
                  </div>
                  <div>
                    Holdout ECE: {generalization.calibration.geographic_holdout_metrics.before.ece.toFixed(4)} →{' '}
                    {generalization.calibration.geographic_holdout_metrics.after.ece.toFixed(4)} · Brier:{' '}
                    {generalization.calibration.geographic_holdout_metrics.after.brier_score.toFixed(4)}
                  </div>
                </div>
              )}

              {/* Coastal Inference Section (Phase 3.8.9) */}
              <div
                style={{
                  marginTop: 4,
                  paddingTop: 5,
                  borderTop: '1px solid rgba(255, 255, 255, 0.08)',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 4,
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 4 }}>
                  <span className="mono" style={{ fontSize: 8.6, fontWeight: 700, color: '#fbbf24' }}>
                    COASTAL INFERENCE (KAKINADA T44QPD)
                  </span>
                  <button
                    type="button"
                    disabled={inferenceBusy || !activeModel}
                    onClick={() => void handleRunCoastalInference()}
                    className="mono"
                    style={{
                      padding: '2px 6px',
                      borderRadius: 4,
                      border: '1px solid rgba(251, 191, 36, 0.45)',
                      background: 'rgba(251, 191, 36, 0.14)',
                      color: '#fde68a',
                      fontSize: 8.1,
                      cursor: inferenceBusy ? 'wait' : 'pointer',
                    }}
                  >
                    {inferenceBusy ? 'Running...' : 'Run Inference'}
                  </button>
                </div>

                {predictionList.length === 0 ? (
                  <div className="mono" style={{ fontSize: 8.1, color: 'var(--text-muted)' }}>
                    No coastal inference runs recorded yet.
                  </div>
                ) : (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                    <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
                      {predictionList.map((p) => {
                        const isOverlayActive =
                          activeSpectralOverlay?.sceneIdentifier === p.scene_identifier &&
                          activeSpectralOverlay?.indexName === `PRED_${p.prediction_id}`;
                        return (
                          <button
                            key={p.prediction_id}
                            type="button"
                            onClick={() => {
                              setSelectedPredictionId(p.prediction_id);
                              if (!onSelectSpectralOverlay) return;
                              if (isOverlayActive) {
                                onSelectSpectralOverlay(null);
                              } else {
                                onSelectSpectralOverlay({
                                  sceneIdentifier: p.scene_identifier,
                                  indexName: `PRED_${p.prediction_id}`,
                                  previewUrl: p.preview_url,
                                  wgs84Bounds: p.wgs84_bounds,
                                  formula: `${p.model_type} (${p.calibration_status})`,
                                  scientificNote: p.disclaimer,
                                  statistics: null,
                                });
                              }
                            }}
                            className="mono"
                            style={{
                              display: 'inline-flex',
                              alignItems: 'center',
                              gap: 4,
                              padding: '2px 6px',
                              borderRadius: 4,
                              border: isOverlayActive
                                ? '1px solid rgba(251, 191, 36, 0.85)'
                                : '1px solid rgba(148, 163, 184, 0.28)',
                              background: isOverlayActive
                                ? 'rgba(251, 191, 36, 0.2)'
                                : 'rgba(15, 23, 42, 0.65)',
                              color: isOverlayActive ? '#fef08a' : 'var(--text-secondary)',
                              fontSize: 8.1,
                              cursor: 'pointer',
                            }}
                          >
                            {isOverlayActive ? <Eye size={9} /> : <EyeOff size={9} />}
                            {p.model_type} · {(p.coverage * 100).toFixed(1)}% cov
                          </button>
                        );
                      })}
                    </div>

                    {activePrediction && (
                      <div
                        className="mono"
                        style={{
                          padding: '5px 6px',
                          borderRadius: 4,
                          border: '1px solid rgba(251, 191, 36, 0.3)',
                          background: 'rgba(251, 191, 36, 0.06)',
                          fontSize: 8.0,
                          color: '#fef3c7',
                          display: 'flex',
                          flexDirection: 'column',
                          gap: 2,
                        }}
                      >
                        <div style={{ fontWeight: 700, color: '#fbbf24' }}>
                          EXPERIMENTAL MODEL OUTPUT · {activePrediction.calibration_status} · REQUIRES HUMAN VERIFICATION
                        </div>
                        <div>
                          Domain: {activePrediction.domain_status} · Schema v{activePrediction.feature_schema_version}
                        </div>
                        <div>
                          Evaluated: {activePrediction.water_pixels_evaluated.toLocaleString()} px · Accepted:{' '}
                          {activePrediction.accepted_pixels.toLocaleString()} ({(activePrediction.coverage * 100).toFixed(2)}%) · Abstained:{' '}
                          {activePrediction.abstained_pixels.toLocaleString()} ({(activePrediction.abstention_rate * 100).toFixed(2)}%)
                        </div>
                        <div style={{ color: '#fde68a' }}>
                          Potential debris-like: {(activePrediction.state_counts.potential_debris_like ?? 0).toLocaleString()} px · Natural:{' '}
                          {(activePrediction.state_counts.natural_floating_material ?? 0).toLocaleString()} px · Lookalike/Water:{' '}
                          {(activePrediction.state_counts.environmental_lookalike ?? 0).toLocaleString()} px
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
