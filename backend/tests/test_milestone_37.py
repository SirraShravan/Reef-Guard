from __future__ import annotations

from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient

from app.main import app
from app.services.baseline_ml import (
    XGBOOST_AVAILABLE,
    evaluate_predictions,
    predict_with_abstention,
    train_and_evaluate_baseline,
)
from app.services.benchmark_taxonomy import resolve_taxonomy_mapping
from app.services.feature_engineering import FEATURE_NAMES, extract_pixel_feature_matrix
from app.services.radiometric_harmonization import harmonize_reflectance_array


def test_taxonomy_mapping_and_guardrails() -> None:
    m_debris = resolve_taxonomy_mapping('marida', 1)
    assert m_debris.normalized_class_name == 'plastic_like_debris'
    assert m_debris.mapping_status == 'partially_mapped'
    assert m_debris.trainable is True

    m_clouds = resolve_taxonomy_mapping('marida', 'Clouds')
    assert m_clouds.mapping_status == 'unmapped'
    assert m_clouds.trainable is False

    m_mixed = resolve_taxonomy_mapping('marida', 15)
    assert m_mixed.normalized_class_name == 'unknown_uncertain'
    assert m_mixed.mapping_status == 'requires_review'
    assert m_mixed.trainable is False

    # Critical guardrail: FloatingObjects generic Floating Object NEVER maps to plastic
    fo = resolve_taxonomy_mapping('floating_objects', 'Floating Object')
    assert fo.normalized_class_name == 'unknown_uncertain'
    assert fo.trainable is False

    unk = resolve_taxonomy_mapping('marida', 'NonExistentLabel')
    assert unk.normalized_class_name == 'unknown_uncertain'
    assert unk.mapping_status == 'requires_review'


def test_radiometric_harmonization_and_feature_engineering() -> None:
    dn = np.array([[0, 1500], [2500, 65000]], dtype=np.uint16)
    sen2cor, prov = harmonize_reflectance_array(dn, domain_id='sen2cor_cdse_l2a')
    assert prov['histogram_matching_applied'] is False
    assert np.isnan(sen2cor[0, 0])
    assert np.isclose(sen2cor[0, 1], 0.05, atol=1e-5)
    assert np.isclose(sen2cor[1, 0], 0.15, atol=1e-5)
    assert np.isnan(sen2cor[1, 1])

    # Feature matrix excludes NaN pixels instead of replacing with zeros
    b02 = np.array([[0.03, np.nan], [0.04, 0.05]], dtype=np.float32)
    b03 = np.array([[0.04, 0.04], [0.05, 0.06]], dtype=np.float32)
    b04 = np.array([[0.03, 0.03], [0.04, 0.05]], dtype=np.float32)
    b06 = np.array([[0.05, 0.05], [0.06, 0.07]], dtype=np.float32)
    b08 = np.array([[0.12, 0.12], [0.10, 0.02]], dtype=np.float32)
    b11 = np.array([[0.04, 0.04], [0.05, 0.01]], dtype=np.float32)

    X, valid_mask = extract_pixel_feature_matrix(
        b02=b02, b03=b03, b04=b04, b06=b06, b08=b08, b11=b11
    )
    assert X.shape == (3, len(FEATURE_NAMES))
    assert not valid_mask[0, 1]


def test_baseline_rf_xgb_evaluation_and_abstention(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr('app.services.baseline_ml.MODELS_DIR', tmp_path / 'models')

    rng = np.random.default_rng(42)
    n_per_class = 40
    # 3 distinct synthetic spectral clusters matching classes 0, 2, 6
    X0 = rng.normal(loc=0.15, scale=0.02, size=(n_per_class, len(FEATURE_NAMES))).astype(np.float32)
    X2 = rng.normal(loc=0.45, scale=0.02, size=(n_per_class, len(FEATURE_NAMES))).astype(np.float32)
    X6 = rng.normal(loc=0.02, scale=0.01, size=(n_per_class, len(FEATURE_NAMES))).astype(np.float32)
    X_train = np.vstack([X0, X2, X6])
    y_train = np.array([0] * n_per_class + [2] * n_per_class + [6] * n_per_class, dtype=np.int32)

    X_eval = np.vstack([X0[:15], X2[:15], X6[:15]])
    y_eval = np.array([0] * 15 + [2] * 15 + [6] * 15, dtype=np.int32)

    rf_meta = train_and_evaluate_baseline(
        model_type='random_forest',
        X_train=X_train,
        y_train=y_train,
        X_eval=X_eval,
        y_eval=y_eval,
        dataset_id='synthetic_test',
        split_metadata={'independent_geographic_test_achieved': False},
        seed=42,
    )
    assert rf_meta['evaluation']['macro_f1'] >= 0.9
    assert rf_meta['evaluation']['calibration']['is_calibrated'] is False
    assert 'majority_class' in rf_meta['evaluation']['baselines']
    assert 'spectral_threshold' in rf_meta['evaluation']['baselines']
    assert (tmp_path / 'models' / rf_meta['model_id'] / 'model.joblib').exists()

    if XGBOOST_AVAILABLE:
        xgb_meta = train_and_evaluate_baseline(
            model_type='xgboost',
            X_train=X_train,
            y_train=y_train,
            X_eval=X_eval,
            y_eval=y_eval,
            dataset_id='synthetic_test',
            split_metadata={'independent_geographic_test_achieved': False},
            seed=42,
        )
        assert xgb_meta['evaluation']['macro_f1'] >= 0.9

    # Abstention check
    probs = np.array([[0.90, 0.05, 0.05], [0.40, 0.35, 0.25]], dtype=np.float32)
    abst = predict_with_abstention(probs, [0, 2, 6], abstention_threshold=0.55)
    assert abst['predicted_class_ids'] == [0, 7]
    assert abst['abstained_count'] == 1

    # Single-class eval gracefully omits ROC-AUC
    single = evaluate_predictions(
        y_true=np.array([0, 0]),
        y_pred=np.array([0, 0]),
        y_prob=np.array([[0.9, 0.1], [0.8, 0.2]]),
        class_ids=[0, 2],
    )
    assert single['roc_auc_ovr'] is None


def test_benchmark_and_model_api_endpoints() -> None:
    client = TestClient(app)

    b_resp = client.get('/api/benchmarks')
    assert b_resp.status_code == 200
    body = b_resp.json()
    assert 'datasets' in body
    assert 'mapping_table' in body
    assert 'harmonization' in body
    # Ensure local filesystem paths are never leaked
    for ds in body['datasets']:
        assert 'local_path' not in ds

    f_resp = client.get('/api/benchmarks/marida/features')
    assert f_resp.status_code == 200
    assert f_resp.json()['feature_count'] == len(FEATURE_NAMES)

    m_resp = client.get('/api/models')
    assert m_resp.status_code == 200
    assert 'models' in m_resp.json()

    # Duplicate/validation check: invalid split_strategy rejected with 422
    bad_train = client.post(
        '/api/models/train',
        json={'benchmark_id': 'marida', 'model_type': 'random_forest', 'split_strategy': 'random_patch'},
    )
    assert bad_train.status_code == 422

    # Missing benchmark training rejected with 422
    missing_bench = client.post(
        '/api/models/train',
        json={'benchmark_id': 'mados', 'model_type': 'random_forest'},
    )
    assert missing_bench.status_code == 422

    missing_m = client.get('/api/models/nonexistent_model_id')
    assert missing_m.status_code == 404
