from __future__ import annotations

from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient

from app.main import app
from app.services.baseline_ml import train_and_evaluate_baseline
from app.services.coastal_inference import classify_with_uncertainty, DISPLAY_STATES
from app.services.feature_engineering import FEATURE_NAMES
from app.services.model_calibration import MulticlassPostHocCalibrator, compute_ece_and_reliability


def test_post_hoc_calibration_metrics_and_no_test_leakage() -> None:
    rng = np.random.default_rng(7)
    n = 300
    probs = rng.dirichlet([2.0, 0.8, 0.8], size=n)
    y_true = np.array([int([0, 2, 6][np.argmax(p)]) if rng.random() > 0.2 else 6 for p in probs], dtype=np.int32)

    raw_metrics = compute_ece_and_reliability(y_true, probs, [0, 2, 6], n_bins=10)
    assert 0.0 <= raw_metrics['ece'] <= 1.0
    assert 0.0 <= raw_metrics['brier_score'] <= 2.0
    assert raw_metrics['multiclass_log_loss'] is not None

    for method in ('sigmoid', 'isotonic', 'temperature'):
        cal = MulticlassPostHocCalibrator(method=method, class_ids=[0, 2, 6])
        cal.fit(probs[:150], y_true[:150])
        cal_probs = cal.transform(probs[150:])
        assert cal_probs.shape == (150, 3)
        assert np.allclose(np.sum(cal_probs, axis=1), 1.0, atol=1e-4)
        assert np.all((cal_probs >= 0.0) & (cal_probs <= 1.0))


def test_uncertainty_abstention_and_ood_states() -> None:
    probs = np.array(
        [
            [0.92, 0.05, 0.03],  # confident class 0 -> potential_debris_like (1)
            [0.40, 0.35, 0.25],  # low max_prob + high entropy -> ambiguous (5)
            [0.56, 0.42, 0.02],  # margin 0.14 >= 0.10 & prob >= 0.55 -> accepted (1)
            [0.88, 0.08, 0.04],  # flagged OOD -> out_of_domain (7)
        ],
        dtype=np.float64,
    )
    ood = np.array([False, False, False, True], dtype=bool)
    res = classify_with_uncertainty(
        probs,
        [0, 2, 6],
        abstention_threshold=0.55,
        max_entropy=0.85,
        min_margin=0.10,
        out_of_domain_mask=ood,
    )
    assert res['display_state'].tolist() == [1, 5, 1, 7]
    assert res['abstained'].tolist() == [0, 1, 0, 1]
    assert DISPLAY_STATES[1] == 'potential_debris_like'
    assert DISPLAY_STATES[5] == 'ambiguous'
    assert DISPLAY_STATES[7] == 'out_of_domain'


def test_milestone_38_api_endpoints(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr('app.services.baseline_ml.MODELS_DIR', tmp_path / 'models')
    monkeypatch.setattr('app.services.model_calibration.MODELS_DIR', tmp_path / 'models')
    monkeypatch.setattr('app.api.endpoints.benchmarks_models.MODELS_DIR', tmp_path / 'models')

    rng = np.random.default_rng(11)
    X0 = rng.normal(loc=0.15, scale=0.02, size=(30, len(FEATURE_NAMES))).astype(np.float32)
    X2 = rng.normal(loc=0.45, scale=0.02, size=(30, len(FEATURE_NAMES))).astype(np.float32)
    X6 = rng.normal(loc=0.02, scale=0.01, size=(30, len(FEATURE_NAMES))).astype(np.float32)
    X = np.vstack([X0, X2, X6])
    y = np.array([0] * 30 + [2] * 30 + [6] * 30, dtype=np.int32)

    meta = train_and_evaluate_baseline(
        model_type='random_forest',
        X_train=X,
        y_train=y,
        X_eval=X[:30],
        y_eval=y[:30],
        dataset_id='synthetic_38',
        split_metadata={'independent_geographic_test_achieved': False},
        seed=42,
    )
    mid = meta['model_id']

    client = TestClient(app)

    cal_status = client.get(f'/api/models/{mid}/calibration')
    assert cal_status.status_code == 200
    assert cal_status.json()['is_calibrated'] is False

    gen_status = client.get(f'/api/models/{mid}/generalization')
    assert gen_status.status_code == 200
    assert gen_status.json()['model_id'] == mid

    missing_pred = client.get('/api/scenes/nonexistent_scene/predictions')
    assert missing_pred.status_code == 404
