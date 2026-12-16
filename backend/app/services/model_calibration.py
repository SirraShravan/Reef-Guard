"""Phase 3.8.3 & 3.8.4: Probability calibration, per-region generalization, and cross-domain sensitivity."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

import joblib
import numpy as np
import rasterio
import sklearn
import xgboost
from fastapi import HTTPException, status
from scipy.optimize import minimize_scalar
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, balanced_accuracy_score, f1_score, log_loss

from app.services.baseline_ml import (
    DEFAULT_GEO_HOLDOUT_TEST_MGRS,
    MARIDA_ROOT,
    MODELS_DIR,
    _load_marida_entries,
    get_saved_model,
    load_marida_geographic_holdout,
)
from app.services.benchmark_taxonomy import NORMALIZED_CLASSES, TAXONOMY_VERSION
from app.services.feature_engineering import FEATURE_NAMES, FEATURE_SCHEMA_VERSION, extract_pixel_feature_matrix
from app.services.radiometric_harmonization import HARMONIZATION_VERSION

CalibrationMethod = Literal['sigmoid', 'isotonic', 'temperature']


def _predict_raw_proba(
    model_bundle: dict[str, Any],
    X: np.ndarray,
) -> np.ndarray:
    clf = model_bundle['model']
    probs = clf.predict_proba(X)
    return np.asarray(probs, dtype=np.float64)


def compute_ece_and_reliability(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    class_ids: list[int],
    *,
    n_bins: int = 10,
) -> dict[str, Any]:
    """Consistent 10-bin ECE, multiclass Brier score, log loss, and reliability diagram."""
    max_conf = np.max(y_prob, axis=1)
    pred_idx = np.argmax(y_prob, axis=1)
    pred_cls = np.array([class_ids[int(i)] for i in pred_idx], dtype=np.int32)
    correct = (pred_cls == y_true).astype(np.float64)

    edges = np.linspace(0.0, 1.0, n_bins + 1)
    bins: list[dict[str, Any]] = []
    ece = 0.0
    n_total = len(y_true)
    for b in range(n_bins):
        lo, hi = float(edges[b]), float(edges[b + 1])
        mask = (max_conf >= lo) & (max_conf <= hi if b == n_bins - 1 else max_conf < hi)
        cnt = int(np.sum(mask))
        if cnt > 0:
            mean_c = float(np.mean(max_conf[mask]))
            emp_acc = float(np.mean(correct[mask]))
            ece += (cnt / n_total) * abs(emp_acc - mean_c)
            bins.append(
                {
                    'bin': f'{lo:.1f}-{hi:.1f}',
                    'count': cnt,
                    'mean_confidence': round(mean_c, 4),
                    'empirical_accuracy': round(emp_acc, 4),
                }
            )

    # Multiclass Brier score: mean over samples of sum_k (p_ik - y_ik)^2
    id_to_col = {cid: idx for idx, cid in enumerate(class_ids)}
    y_onehot = np.zeros_like(y_prob, dtype=np.float64)
    for row_i, cid in enumerate(y_true):
        col = id_to_col.get(int(cid))
        if col is not None:
            y_onehot[row_i, col] = 1.0
    brier = float(np.mean(np.sum((y_prob - y_onehot) ** 2, axis=1)))
    eps_prob = np.clip(y_prob, 1e-7, 1.0 - 1e-7)
    eps_prob = eps_prob / np.sum(eps_prob, axis=1, keepdims=True)
    try:
        nll = float(log_loss(y_true, eps_prob, labels=class_ids))
    except Exception:
        nll = float('nan')

    per_class_cal: dict[str, Any] = {}
    for col_idx, cid in enumerate(class_ids):
        y_bin = (y_true == cid).astype(np.float64)
        sup = int(np.sum(y_bin))
        if sup < 20:
            continue
        p_c = y_prob[:, col_idx]
        c_brier = float(np.mean((p_c - y_bin) ** 2))
        c_ece = 0.0
        for b in range(n_bins):
            lo, hi = float(edges[b]), float(edges[b + 1])
            m = (p_c >= lo) & (p_c <= hi if b == n_bins - 1 else p_c < hi)
            cnt = int(np.sum(m))
            if cnt > 0:
                c_ece += (cnt / len(y_true)) * abs(float(np.mean(y_bin[m])) - float(np.mean(p_c[m])))
        cname = NORMALIZED_CLASSES.get(cid, {}).get('name', f'class_{cid}')
        per_class_cal[cname] = {
            'support': sup,
            'ece_ovr': round(c_ece, 4),
            'brier_ovr': round(c_brier, 4),
        }

    return {
        'n_bins': n_bins,
        'sample_count': int(n_total),
        'accuracy': round(float(accuracy_score(y_true, pred_cls)), 4),
        'balanced_accuracy': round(float(balanced_accuracy_score(y_true, pred_cls)), 4),
        'macro_f1': round(float(f1_score(y_true, pred_cls, average='macro', zero_division=0)), 4),
        'ece': round(ece, 4),
        'brier_score': round(brier, 4),
        'multiclass_log_loss': round(nll, 4) if np.isfinite(nll) else None,
        'reliability_diagram': bins,
        'per_class_calibration': per_class_cal,
    }


class MulticlassPostHocCalibrator:
    """Post-hoc probability calibrator supporting sigmoid (Platt), isotonic, and temperature scaling."""

    def __init__(self, method: CalibrationMethod, class_ids: list[int]) -> None:
        self.method = method
        self.class_ids = list(class_ids)
        self._models: list[Any] = []
        self._temperature: float = 1.0

    def fit(self, raw_probs: np.ndarray, y_true: np.ndarray) -> 'MulticlassPostHocCalibrator':
        eps = np.clip(raw_probs, 1e-7, 1.0 - 1e-7)
        if self.method == 'temperature':
            logits = np.log(eps)
            id_to_col = {cid: idx for idx, cid in enumerate(self.class_ids)}
            y_idx = np.array([id_to_col[int(c)] for c in y_true], dtype=np.int32)

            def _nll(temp: float) -> float:
                scaled = logits / temp
                scaled -= np.max(scaled, axis=1, keepdims=True)
                exp_s = np.exp(scaled)
                probs = exp_s / np.sum(exp_s, axis=1, keepdims=True)
                return -float(np.mean(np.log(np.clip(probs[np.arange(len(y_idx)), y_idx], 1e-9, 1.0))))

            res = minimize_scalar(_nll, bounds=(0.1, 10.0), method='bounded')
            self._temperature = float(res.x)
            return self

        self._models = []
        for col_idx, cid in enumerate(self.class_ids):
            y_bin = (y_true == cid).astype(np.int32)
            p_col = eps[:, col_idx]
            if len(np.unique(y_bin)) < 2:
                self._models.append(None)
                continue
            if self.method == 'sigmoid':
                lr = LogisticRegression(C=1.0, max_iter=500)
                logits_col = np.log(p_col / (1.0 - p_col)).reshape(-1, 1)
                lr.fit(logits_col, y_bin)
                self._models.append(lr)
            else:
                iso = IsotonicRegression(out_of_bounds='clip')
                iso.fit(p_col, y_bin)
                self._models.append(iso)
        return self

    def transform(self, raw_probs: np.ndarray) -> np.ndarray:
        eps = np.clip(raw_probs, 1e-7, 1.0 - 1e-7)
        if self.method == 'temperature':
            logits = np.log(eps) / self._temperature
            logits -= np.max(logits, axis=1, keepdims=True)
            exp_s = np.exp(logits)
            return exp_s / np.sum(exp_s, axis=1, keepdims=True)

        cols = np.zeros_like(eps, dtype=np.float64)
        for col_idx, model in enumerate(self._models):
            p_col = eps[:, col_idx]
            if model is None:
                cols[:, col_idx] = p_col
            elif self.method == 'sigmoid':
                logits_col = np.log(p_col / (1.0 - p_col)).reshape(-1, 1)
                cols[:, col_idx] = model.predict_proba(logits_col)[:, 1]
            else:
                cols[:, col_idx] = model.predict(p_col)

        row_sums = np.sum(cols, axis=1, keepdims=True)
        safe_sums = np.where(row_sums > 1e-9, row_sums, 1.0)
        out = cols / safe_sums
        zero_rows = (row_sums[:, 0] <= 1e-9)
        if np.any(zero_rows):
            out[zero_rows] = eps[zero_rows] / np.sum(eps[zero_rows], axis=1, keepdims=True)
        return out


def load_marida_calibration_split(
    *,
    excluded_scenes: set[str],
    excluded_mgrs: set[str],
    max_patches: int = 350,
    max_pixels_per_patch: int = 1200,
    seed: int = 42,
) -> dict[str, Any]:
    """Load scene-disjoint & MGRS-disjoint validation pixels from MARIDA val_X.txt (or remaining train_X.txt)."""
    splits_dir = MARIDA_ROOT / 'splits'
    patches_dir = MARIDA_ROOT / 'patches'
    if not splits_dir.exists() or not patches_dir.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail='MARIDA dataset not found locally for calibration.',
        )

    candidates: list[str] = []
    for fname in ('val_X.txt', 'train_X.txt'):
        sf = splits_dir / fname
        if not sf.exists():
            continue
        for line in sf.read_text(encoding='utf-8').splitlines():
            entry = line.strip()
            if not entry:
                continue
            pref = entry if entry.startswith('S2_') else f'S2_{entry}'
            parts = pref.split('_')
            folder = '_'.join(parts[:-1])
            mgrs = parts[2] if len(parts) >= 3 else 'unknown'
            if folder in excluded_scenes or mgrs in excluded_mgrs:
                continue
            candidates.append(entry)

    rng = np.random.default_rng(seed + 101)
    loaded = _load_marida_entries(
        patches_dir=patches_dir,
        entries=candidates,
        max_patches=max_patches,
        max_pixels_per_patch=max_pixels_per_patch,
        rng=rng,
    )
    if len(loaded['y']) == 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail='No scene-disjoint calibration pixels available after excluding training and test scenes.',
        )
    return loaded


def calibrate_saved_model(
    model_id: str,
    *,
    method: CalibrationMethod = 'sigmoid',
    seed: int = 42,
) -> dict[str, Any]:
    """Fit post-hoc calibration on scene-disjoint validation data and evaluate on geographic holdout."""
    meta = get_saved_model(model_id)
    model_dir = MODELS_DIR / model_id
    bundle = joblib.load(model_dir / 'model.joblib')
    class_ids: list[int] = list(bundle['class_ids'])

    train_scenes = set((meta.get('split_metadata') or {}).get('train_scenes') or [])
    eval_scenes = set((meta.get('split_metadata') or {}).get('eval_scenes') or [])
    eval_mgrs = set((meta.get('split_metadata') or {}).get('eval_mgrs_regions') or DEFAULT_GEO_HOLDOUT_TEST_MGRS)

    cal_split = load_marida_calibration_split(
        excluded_scenes=train_scenes | eval_scenes,
        excluded_mgrs=eval_mgrs,
        seed=seed,
    )
    X_cal, y_cal = cal_split['X'], cal_split['y']
    raw_cal_probs = _predict_raw_proba(bundle, X_cal)

    calibrator = MulticlassPostHocCalibrator(method=method, class_ids=class_ids)
    calibrator.fit(raw_cal_probs, y_cal)
    cal_after_probs = calibrator.transform(raw_cal_probs)

    # Evaluate on the independent geographic holdout test set (never used to fit!)
    holdout = load_marida_geographic_holdout(max_patches_per_split=800, max_pixels_per_patch=1200, seed=seed)
    X_test, y_test = holdout['splits']['test']['X'], holdout['splits']['test']['y']
    raw_test_probs = _predict_raw_proba(bundle, X_test)
    cal_test_probs = calibrator.transform(raw_test_probs)

    cal_before_metrics = compute_ece_and_reliability(y_cal, raw_cal_probs, class_ids)
    cal_after_metrics = compute_ece_and_reliability(y_cal, cal_after_probs, class_ids)
    test_before_metrics = compute_ece_and_reliability(y_test, raw_test_probs, class_ids)
    test_after_metrics = compute_ece_and_reliability(y_test, cal_test_probs, class_ids)

    joblib.dump(
        {
            'calibrator': calibrator,
            'method': method,
            'class_ids': class_ids,
            'model_id': model_id,
        },
        model_dir / f'calibrator_{method}.joblib',
    )

    report = {
        'model_id': model_id,
        'model_type': meta['model_type'],
        'calibration_method': method,
        'temperature': round(calibrator._temperature, 4) if method == 'temperature' else None,
        'is_calibrated': True,
        'feature_schema_version': FEATURE_SCHEMA_VERSION,
        'taxonomy_version': TAXONOMY_VERSION,
        'harmonization_version': HARMONIZATION_VERSION,
        'random_seed': seed,
        'dependency_versions': {
            'scikit_learn': sklearn.__version__,
            'xgboost': xgboost.__version__,
            'numpy': np.__version__,
        },
        'calibration_split': {
            'dataset_id': 'marida_val_scene_disjoint',
            'scenes': cal_split['scenes'],
            'mgrs_regions': cal_split['mgrs_regions'],
            'sample_count': int(len(y_cal)),
            'class_counts': cal_split['class_counts'],
            'disjoint_from_train_scenes': len(set(cal_split['scenes']).intersection(train_scenes)) == 0,
            'disjoint_from_test_mgrs': len(set(cal_split['mgrs_regions']).intersection(eval_mgrs)) == 0,
        },
        'calibration_split_metrics': {
            'before': cal_before_metrics,
            'after': cal_after_metrics,
        },
        'geographic_holdout_metrics': {
            'test_mgrs_regions': holdout['splits']['test']['mgrs_regions'],
            'before': test_before_metrics,
            'after': test_after_metrics,
        },
        'calibrated_at_utc': datetime.now(timezone.utc).isoformat(),
        'caveat': (
            'Calibration reduces probability miscalibration on MARIDA ACOLITE water domains, '
            'but does not guarantee calibration under Sen2Cor L2A coastal domain shift or resolve class confusion.'
        ),
    }
    (model_dir / f'calibration_{method}.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    (model_dir / 'calibration_latest.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    return report


def evaluate_geographic_per_region(model_id: str, *, seed: int = 42) -> dict[str, Any]:
    """Evaluate a saved model separately on each held-out MGRS coastal region."""
    meta = get_saved_model(model_id)
    model_dir = MODELS_DIR / model_id
    bundle = joblib.load(model_dir / 'model.joblib')
    class_ids: list[int] = list(bundle['class_ids'])

    splits_dir = MARIDA_ROOT / 'splits'
    patches_dir = MARIDA_ROOT / 'patches'
    all_entries: list[str] = []
    for fname in ('train_X.txt', 'val_X.txt', 'test_X.txt'):
        sf = splits_dir / fname
        if sf.exists():
            all_entries.extend(line.strip() for line in sf.read_text(encoding='utf-8').splitlines() if line.strip())

    per_region: dict[str, Any] = {}
    rng = np.random.default_rng(seed)
    for mgrs in sorted(DEFAULT_GEO_HOLDOUT_TEST_MGRS):
        m_entries = [
            e for e in all_entries
            if ((e if e.startswith('S2_') else f'S2_{e}').split('_')[2] == mgrs)
        ]
        loaded = _load_marida_entries(
            patches_dir=patches_dir,
            entries=m_entries,
            max_patches=250,
            max_pixels_per_patch=1200,
            rng=rng,
        )
        if len(loaded['y']) == 0:
            continue
        probs = _predict_raw_proba(bundle, loaded['X'])
        pred_cls = np.array([class_ids[int(i)] for i in np.argmax(probs, axis=1)], dtype=np.int32)
        y_true = loaded['y']
        per_cls: dict[str, Any] = {}
        for cid in sorted(set(int(c) for c in np.unique(y_true))):
            cname = NORMALIZED_CLASSES.get(cid, {}).get('name', f'class_{cid}')
            tp = int(np.sum((y_true == cid) & (pred_cls == cid)))
            fp = int(np.sum((y_true != cid) & (pred_cls == cid)))
            fn = int(np.sum((y_true == cid) & (pred_cls != cid)))
            prec = round(tp / (tp + fp), 4) if (tp + fp) > 0 else 0.0
            rec = round(tp / (tp + fn), 4) if (tp + fn) > 0 else 0.0
            f1 = round((2 * prec * rec) / (prec + rec), 4) if (prec + rec) > 0 else 0.0
            per_cls[cname] = {'precision': prec, 'recall': rec, 'f1': f1, 'support': int(np.sum(y_true == cid))}
        per_region[mgrs] = {
            'sample_count': int(len(y_true)),
            'scene_count': len(loaded['scenes']),
            'accuracy': round(float(accuracy_score(y_true, pred_cls)), 4),
            'balanced_accuracy': round(float(balanced_accuracy_score(y_true, pred_cls)), 4),
            'macro_f1': round(float(f1_score(y_true, pred_cls, average='macro', zero_division=0)), 4),
            'per_class': per_cls,
        }

    result = {
        'model_id': model_id,
        'model_type': meta['model_type'],
        'evaluated_at_utc': datetime.now(timezone.utc).isoformat(),
        'per_mgrs_region': per_region,
    }
    (model_dir / 'geographic_breakdown.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    return result


def evaluate_cross_processor_sensitivity(
    model_id: str,
    *,
    coastal_scene_id: str = 'S2C_MSIL2A_20261210T050211_N0513_R119_T44QPD_20261210T075744',
) -> dict[str, Any]:
    """Compare ACOLITE (MARIDA) vs Sen2Cor L2A (Kakinada) feature distributions and prediction sensitivity."""
    meta = get_saved_model(model_id)
    model_dir = MODELS_DIR / model_id
    bundle = joblib.load(model_dir / 'model.joblib')
    class_ids: list[int] = list(bundle['class_ids'])

    holdout = load_marida_geographic_holdout(max_patches_per_split=150, max_pixels_per_patch=300, seed=42)
    X_marida = holdout['splits']['test']['X']

    # Check if real Kakinada L2A rasters exist locally
    processed_root = Path(__file__).resolve().parents[2] / 'data' / 'processed' / coastal_scene_id
    sat_root = Path(__file__).resolve().parents[2] / 'data' / 'satellite' / coastal_scene_id
    b02_p = sat_root / 'B02.jp2' if (sat_root / 'B02.jp2').exists() else sat_root / 'B02_10m.jp2'
    b03_p = sat_root / 'B03.jp2' if (sat_root / 'B03.jp2').exists() else sat_root / 'B03_10m.jp2'
    b04_p = sat_root / 'B04.jp2' if (sat_root / 'B04.jp2').exists() else sat_root / 'B04_10m.jp2'
    b08_p = sat_root / 'B08.jp2' if (sat_root / 'B08.jp2').exists() else sat_root / 'B08_10m.jp2'
    b06_p = processed_root / 'aligned' / 'B06_aligned_10m.tif'
    b11_p = processed_root / 'aligned' / 'B11_aligned_10m.tif'
    wm_p = processed_root / 'masks' / 'water_mask.tif'

    kakinada_stats: dict[str, Any] = {'available': False}
    if all(p.exists() for p in (b02_p, b03_p, b04_p, b08_p, b06_p, b11_p, wm_p)):
        from rasterio.windows import Window
        from app.services.radiometric_harmonization import harmonize_reflectance_array

        win = Window(5500, 5500, 512, 512)
        with (
            rasterio.open(b02_p) as s2,
            rasterio.open(b03_p) as s3,
            rasterio.open(b04_p) as s4,
            rasterio.open(b08_p) as s8,
            rasterio.open(b06_p) as s6,
            rasterio.open(b11_p) as s11,
            rasterio.open(wm_p) as swm,
        ):
            wm = swm.read(1, window=win) == 1
            b02, _ = harmonize_reflectance_array(s2.read(1, window=win), domain_id='sen2cor_cdse_l2a')
            b03, _ = harmonize_reflectance_array(s3.read(1, window=win), domain_id='sen2cor_cdse_l2a')
            b04, _ = harmonize_reflectance_array(s4.read(1, window=win), domain_id='sen2cor_cdse_l2a')
            b06, _ = harmonize_reflectance_array(s6.read(1, window=win), domain_id='sen2cor_cdse_l2a')
            b08, _ = harmonize_reflectance_array(s8.read(1, window=win), domain_id='sen2cor_cdse_l2a')
            b11, _ = harmonize_reflectance_array(s11.read(1, window=win), domain_id='sen2cor_cdse_l2a')

        X_kak, _ = extract_pixel_feature_matrix(
            b02=b02, b03=b03, b04=b04, b06=b06, b08=b08, b11=b11, mask=wm
        )
        if len(X_kak) > 0:
            probs_kak = _predict_raw_proba(bundle, X_kak)
            max_p = np.max(probs_kak, axis=1)
            pred_cls = np.array([class_ids[int(i)] for i in np.argmax(probs_kak, axis=1)])
            dist = {
                NORMALIZED_CLASSES[int(c)]['name']: int(cnt)
                for c, cnt in zip(*np.unique(pred_cls, return_counts=True))
            }
            # Sensitivity test: +/- 0.01 reflectance shift across visible/NIR/SWIR bands
            X_shifted = X_kak.copy()
            X_shifted[:, :6] = np.clip(X_shifted[:, :6] + 0.01, -0.05, 1.5)
            probs_shift = _predict_raw_proba(bundle, X_shifted)
            pred_shift = np.array([class_ids[int(i)] for i in np.argmax(probs_shift, axis=1)])
            flip_rate = float(np.mean(pred_shift != pred_cls))

            key_feats = ('B02', 'B04', 'B08', 'B11', 'NDVI', 'FDI_STANDARD', 'BRIGHT_SURFACE_INDICATOR')
            feat_shift = {}
            for fn in key_feats:
                idx = FEATURE_NAMES.index(fn)
                feat_shift[fn] = {
                    'marida_acolite_mean': round(float(np.mean(X_marida[:, idx])), 4),
                    'kakinada_sen2cor_mean': round(float(np.mean(X_kak[:, idx])), 4),
                    'mean_delta': round(float(np.mean(X_kak[:, idx]) - np.mean(X_marida[:, idx])), 4),
                }
            kakinada_stats = {
                'available': True,
                'scene_id': coastal_scene_id,
                'sampled_water_pixels': int(len(X_kak)),
                'mean_max_probability': round(float(np.mean(max_p)), 4),
                'abstention_rate_055': round(float(np.mean(max_p < 0.55)), 4),
                'class_distribution': dist,
                'plus_001_reflectance_flip_rate': round(flip_rate, 4),
                'feature_distribution_shift': feat_shift,
            }

    report = {
        'model_id': model_id,
        'model_type': meta['model_type'],
        'mados_cross_dataset_status': 'blocked_not_downloaded_locally_3.76gb_archive',
        'sen2cor_vs_acolite': kakinada_stats,
        'evaluated_at_utc': datetime.now(timezone.utc).isoformat(),
    }
    (model_dir / 'cross_domain_sensitivity.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    return report
