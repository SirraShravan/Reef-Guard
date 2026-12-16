"""Baseline ML training, evaluation, calibration & abstention (Milestone 3.7.4 & 3.7.5)."""

from __future__ import annotations

import json
import threading
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import rasterio
from fastapi import HTTPException, status
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.utils.class_weight import compute_sample_weight
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.model_version import ModelVersion
from app.services.benchmark_taxonomy import (
    NORMALIZED_CLASSES,
    TAXONOMY_VERSION,
    resolve_taxonomy_mapping,
)
from app.services.dataset_preparation import split_samples_by_scene
from app.services.feature_engineering import (
    FEATURE_NAMES,
    FEATURE_SCHEMA_VERSION,
    extract_pixel_feature_matrix,
)
from app.services.radiometric_harmonization import (
    HARMONIZATION_VERSION,
    MARIDA_BAND_INDEX,
    harmonize_reflectance_array,
)

try:
    from xgboost import XGBClassifier

    XGBOOST_AVAILABLE = True
except Exception:
    XGBClassifier = None  # type: ignore[assignment]
    XGBOOST_AVAILABLE = False

MODELS_DIR = Path(__file__).resolve().parents[2] / 'data' / 'models'
MARIDA_ROOT = Path(__file__).resolve().parents[2] / 'data' / 'datasets' / 'marida'

_TRAIN_LOCK = threading.Lock()
_ACTIVE_JOBS: set[str] = set()


def _model_dir(model_id: str) -> Path:
    return MODELS_DIR / model_id


def predict_with_abstention(
    probabilities: np.ndarray,
    class_ids: list[int],
    *,
    abstention_threshold: float = 0.55,
) -> dict[str, Any]:
    """Return class predictions with abstention to unknown_uncertain (7) when max prob < threshold."""
    if probabilities.ndim != 2 or probabilities.shape[0] == 0:
        return {'predicted_class_ids': [], 'abstained_count': 0, 'abstention_rate': 0.0}
    max_probs = np.max(probabilities, axis=1)
    arg_idx = np.argmax(probabilities, axis=1)
    raw_preds = np.array([class_ids[int(i)] for i in arg_idx], dtype=np.int32)
    abstain_mask = max_probs < abstention_threshold
    final_preds = np.where(abstain_mask, 7, raw_preds)
    abstained_count = int(np.sum(abstain_mask))
    return {
        'predicted_class_ids': final_preds.tolist(),
        'max_probabilities': max_probs.tolist(),
        'abstained_count': abstained_count,
        'abstention_rate': round(abstained_count / len(final_preds), 4),
        'abstention_threshold': abstention_threshold,
    }


def _compute_calibration_summary(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    class_ids: list[int],
    *,
    n_bins: int = 5,
) -> dict[str, Any]:
    max_conf = np.max(y_prob, axis=1)
    pred_idx = np.argmax(y_prob, axis=1)
    pred_cls = np.array([class_ids[int(i)] for i in pred_idx])
    correct = (pred_cls == y_true).astype(np.float64)

    bins: list[dict[str, Any]] = []
    ece = 0.0
    n_total = len(y_true)
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    for b in range(n_bins):
        lo, hi = float(edges[b]), float(edges[b + 1])
        if b == n_bins - 1:
            mask = (max_conf >= lo) & (max_conf <= hi)
        else:
            mask = (max_conf >= lo) & (max_conf < hi)
        cnt = int(np.sum(mask))
        if cnt > 0:
            avg_conf = float(np.mean(max_conf[mask]))
            acc = float(np.mean(correct[mask]))
            ece += (cnt / n_total) * abs(acc - avg_conf)
            bins.append(
                {
                    'bin': f'{lo:.1f}-{hi:.1f}',
                    'count': cnt,
                    'mean_confidence': round(avg_conf, 4),
                    'empirical_accuracy': round(acc, 4),
                }
            )
    return {
        'is_calibrated': False,
        'expected_calibration_error': round(ece, 4),
        'bins': bins,
        'note': 'Raw tree probabilities are uncalibrated; do not present as calibrated confidence without Platt/isotonic calibration.',
    }


def _spectral_threshold_baseline_predict(X: np.ndarray) -> np.ndarray:
    """Simple heuristic spectral-threshold baseline using FDI_STANDARD, NDVI, BRIGHT_SURFACE."""
    idx_ndvi = FEATURE_NAMES.index('NDVI')
    idx_fdi = FEATURE_NAMES.index('FDI_STANDARD')
    idx_bright = FEATURE_NAMES.index('BRIGHT_SURFACE_INDICATOR')

    ndvi = X[:, idx_ndvi]
    fdi = X[:, idx_fdi]
    bright = X[:, idx_bright]

    preds = np.full(X.shape[0], 6, dtype=np.int32)  # water_background
    preds[bright >= 0.35] = 4  # foam_surface_features
    preds[ndvi >= 0.25] = 2  # seaweed_sargassum_vegetation
    preds[(fdi >= 0.01) & (ndvi < 0.25) & (bright < 0.35)] = 0  # plastic_like_debris
    return preds


def evaluate_predictions(
    *,
    y_true: np.ndarray,
    y_pred: np.ndarray,
    y_prob: np.ndarray | None,
    class_ids: list[int],
    X_eval: np.ndarray | None = None,
    majority_class_id: int | None = None,
) -> dict[str, Any]:
    if len(y_true) == 0:
        raise ValueError('Cannot evaluate on zero samples.')

    labels = sorted(set(class_ids) | set(int(v) for v in np.unique(y_true)))
    cm = confusion_matrix(y_true, y_pred, labels=labels)
    prec_pc = precision_score(y_true, y_pred, labels=labels, average=None, zero_division=0)
    rec_pc = recall_score(y_true, y_pred, labels=labels, average=None, zero_division=0)
    f1_pc = f1_score(y_true, y_pred, labels=labels, average=None, zero_division=0)

    per_class: dict[str, dict[str, Any]] = {}
    for i, cid in enumerate(labels):
        tp = int(cm[i, i])
        fp = int(np.sum(cm[:, i]) - tp)
        fn = int(np.sum(cm[i, :]) - tp)
        denom = tp + fp + fn
        iou = round(tp / denom, 4) if denom > 0 else 0.0
        support = int(np.sum(y_true == cid))
        cname = NORMALIZED_CLASSES.get(cid, {}).get('name', f'class_{cid}')
        per_class[cname] = {
            'class_id': cid,
            'precision': round(float(prec_pc[i]), 4),
            'recall': round(float(rec_pc[i]), 4),
            'f1': round(float(f1_pc[i]), 4),
            'iou': iou,
            'support': support,
        }

    roc_auc_ovr: float | None = None
    roc_auc_note = 'Computed via multiclass OvR.'
    if y_prob is not None and len(class_ids) >= 2:
        present_in_true = set(int(v) for v in np.unique(y_true))
        if present_in_true == set(class_ids):
            try:
                if len(class_ids) == 2:
                    roc_auc_ovr = round(float(roc_auc_score(y_true == class_ids[1], y_prob[:, 1])), 4)
                else:
                    roc_auc_ovr = round(
                        float(roc_auc_score(y_true, y_prob, multi_class='ovr', labels=class_ids)),
                        4,
                    )
            except Exception as exc:
                roc_auc_note = f'ROC-AUC unavailable: {exc}'
        else:
            roc_auc_note = 'ROC-AUC omitted because evaluation split lacks some trained classes.'
    else:
        roc_auc_note = 'ROC-AUC omitted (probabilities unavailable or < 2 classes).'

    metrics: dict[str, Any] = {
        'sample_count': int(len(y_true)),
        'accuracy': round(float(accuracy_score(y_true, y_pred)), 4),
        'balanced_accuracy': round(float(balanced_accuracy_score(y_true, y_pred)), 4),
        'macro_precision': round(float(precision_score(y_true, y_pred, average='macro', zero_division=0)), 4),
        'macro_recall': round(float(recall_score(y_true, y_pred, average='macro', zero_division=0)), 4),
        'macro_f1': round(float(f1_score(y_true, y_pred, average='macro', zero_division=0)), 4),
        'weighted_f1': round(float(f1_score(y_true, y_pred, average='weighted', zero_division=0)), 4),
        'roc_auc_ovr': roc_auc_ovr,
        'roc_auc_note': roc_auc_note,
        'labels': [NORMALIZED_CLASSES.get(c, {}).get('name', f'class_{c}') for c in labels],
        'confusion_matrix': cm.tolist(),
        'per_class': per_class,
    }

    if y_prob is not None:
        metrics['calibration'] = _compute_calibration_summary(y_true, y_prob, class_ids)
        metrics['abstention_preview_055'] = {
            k: v
            for k, v in predict_with_abstention(y_prob, class_ids, abstention_threshold=0.55).items()
            if k in ('abstained_count', 'abstention_rate', 'abstention_threshold')
        }

    # Baselines comparison
    baselines: dict[str, Any] = {}
    if majority_class_id is not None:
        maj_pred = np.full(len(y_true), majority_class_id, dtype=np.int32)
        baselines['majority_class'] = {
            'majority_class_id': majority_class_id,
            'accuracy': round(float(accuracy_score(y_true, maj_pred)), 4),
            'balanced_accuracy': round(float(balanced_accuracy_score(y_true, maj_pred)), 4),
            'macro_f1': round(float(f1_score(y_true, maj_pred, average='macro', zero_division=0)), 4),
        }
    if X_eval is not None:
        thr_pred = _spectral_threshold_baseline_predict(X_eval)
        baselines['spectral_threshold'] = {
            'accuracy': round(float(accuracy_score(y_true, thr_pred)), 4),
            'balanced_accuracy': round(float(balanced_accuracy_score(y_true, thr_pred)), 4),
            'macro_f1': round(float(f1_score(y_true, thr_pred, average='macro', zero_division=0)), 4),
        }
    metrics['baselines'] = baselines
    return metrics


def _load_marida_entries(
    *,
    patches_dir: Path,
    entries: list[str],
    max_patches: int,
    max_pixels_per_patch: int,
    rng: np.random.Generator,
) -> dict[str, Any]:
    X_parts: list[np.ndarray] = []
    y_parts: list[np.ndarray] = []
    scenes_used: set[str] = set()
    regions_used: set[str] = set()
    patches_loaded = 0
    unmapped_pixels = 0

    for entry in entries:
        if patches_loaded >= max_patches:
            break
        # Format in splits/*.txt: 1-12-19_48MYU_0 -> folder S2_1-12-19_48MYU / S2_1-12-19_48MYU_0.tif
        prefixed = entry if entry.startswith('S2_') else f'S2_{entry}'
        parts = prefixed.split('_')
        scene_folder = '_'.join(parts[:-1]) if len(parts) >= 4 else prefixed
        mgrs_region = parts[2] if len(parts) >= 3 else 'unknown'
        img_path = patches_dir / scene_folder / f'{prefixed}.tif'
        cl_path = patches_dir / scene_folder / f'{prefixed}_cl.tif'
        if not img_path.exists() or not cl_path.exists():
            continue

        with rasterio.open(img_path) as src, rasterio.open(cl_path) as cl_src:
            if src.count < 11 or src.shape != cl_src.shape:
                continue
            img = src.read()
            cl = cl_src.read(1)

        unique_cids = [int(c) for c in np.unique(cl) if int(c) > 0]
        if not unique_cids:
            continue

        b02, _ = harmonize_reflectance_array(img[MARIDA_BAND_INDEX['B02']], domain_id='acolite_marida')
        b03, _ = harmonize_reflectance_array(img[MARIDA_BAND_INDEX['B03']], domain_id='acolite_marida')
        b04, _ = harmonize_reflectance_array(img[MARIDA_BAND_INDEX['B04']], domain_id='acolite_marida')
        b06, _ = harmonize_reflectance_array(img[MARIDA_BAND_INDEX['B06']], domain_id='acolite_marida')
        b08, _ = harmonize_reflectance_array(img[MARIDA_BAND_INDEX['B08']], domain_id='acolite_marida')
        b11, _ = harmonize_reflectance_array(img[MARIDA_BAND_INDEX['B11']], domain_id='acolite_marida')

        labeled_mask = cl > 0
        X_patch, valid_mask = extract_pixel_feature_matrix(
            b02=b02,
            b03=b03,
            b04=b04,
            b06=b06,
            b08=b08,
            b11=b11,
            mask=labeled_mask,
        )
        if X_patch.shape[0] == 0:
            continue

        raw_labels = cl[valid_mask]
        norm_labels = np.full(raw_labels.shape, -1, dtype=np.int32)
        for cid in unique_cids:
            mapping = resolve_taxonomy_mapping('marida', cid)
            if mapping.trainable and mapping.normalized_class_id is not None:
                norm_labels[raw_labels == cid] = mapping.normalized_class_id
            else:
                unmapped_pixels += int(np.sum(raw_labels == cid))

        keep = norm_labels >= 0
        if not np.any(keep):
            continue

        X_keep = X_patch[keep]
        y_keep = norm_labels[keep]
        if X_keep.shape[0] > max_pixels_per_patch:
            idx = rng.choice(X_keep.shape[0], size=max_pixels_per_patch, replace=False)
            X_keep = X_keep[idx]
            y_keep = y_keep[idx]

        X_parts.append(X_keep)
        y_parts.append(y_keep)
        scenes_used.add(scene_folder)
        regions_used.add(mgrs_region)
        patches_loaded += 1

    X_split = np.vstack(X_parts) if X_parts else np.empty((0, len(FEATURE_NAMES)), dtype=np.float32)
    y_split = np.concatenate(y_parts) if y_parts else np.empty((0,), dtype=np.int32)
    return {
        'X': X_split,
        'y': y_split,
        'patches_loaded': patches_loaded,
        'scenes': sorted(scenes_used),
        'mgrs_regions': sorted(regions_used),
        'unmapped_or_excluded_pixels': unmapped_pixels,
        'class_counts': {
            NORMALIZED_CLASSES[int(k)]['name']: int(v)
            for k, v in zip(*np.unique(y_split, return_counts=True))
        }
        if len(y_split) > 0
        else {},
    }


def load_marida_pixel_dataset(
    marida_root: Path | None = None,
    *,
    max_patches_per_split: int = 80,
    max_pixels_per_patch: int = 1200,
    seed: int = 42,
) -> dict[str, Any]:
    """Load real MARIDA patches using official scene-grouped splits without spatial leakage."""
    root = marida_root or MARIDA_ROOT
    patches_dir = root / 'patches'
    splits_dir = root / 'splits'
    if not patches_dir.exists() or not splits_dir.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail='MARIDA dataset is not downloaded/extracted under data/datasets/marida.',
        )

    rng = np.random.default_rng(seed)
    split_data: dict[str, dict[str, Any]] = {}
    all_scenes: dict[str, set[str]] = {}
    all_regions: dict[str, set[str]] = {}

    for split_name, fname in (('train', 'train_X.txt'), ('val', 'val_X.txt'), ('test', 'test_X.txt')):
        split_file = splits_dir / fname
        if not split_file.exists():
            continue
        entries = [line.strip() for line in split_file.read_text(encoding='utf-8').splitlines() if line.strip()]
        loaded_split = _load_marida_entries(
            patches_dir=patches_dir,
            entries=entries,
            max_patches=max_patches_per_split,
            max_pixels_per_patch=max_pixels_per_patch,
            rng=rng,
        )
        all_scenes[split_name] = set(loaded_split['scenes'])
        all_regions[split_name] = set(loaded_split['mgrs_regions'])
        split_data[split_name] = loaded_split

    train_val_regions = all_regions.get('train', set()) | all_regions.get('val', set())
    test_regions = all_regions.get('test', set())
    geo_independent = len(test_regions) > 0 and len(test_regions.intersection(train_val_regions)) == 0
    scene_leakage = len((all_scenes.get('train', set()) | all_scenes.get('val', set())).intersection(all_scenes.get('test', set()))) > 0

    return {
        'dataset_id': 'marida',
        'domain_id': 'acolite_marida',
        'splits': split_data,
        'scene_leakage_detected': scene_leakage,
        'independent_geographic_test_achieved': geo_independent,
        'note': (
            'Official MARIDA scene-level splits used. '
            + (
                'Test MGRS tiles are geographically disjoint from train/val.'
                if geo_independent
                else 'Note: some MGRS coastal regions appear across splits (scene-date separation, not full regional separation).'
            )
        ),
    }


DEFAULT_GEO_HOLDOUT_TEST_MGRS = frozenset({'18QYF', '18QYG', '36JUN', '48PZC', '50LLR', '51PTS'})


def load_marida_geographic_holdout(
    marida_root: Path | None = None,
    *,
    holdout_mgrs: frozenset[str] = DEFAULT_GEO_HOLDOUT_TEST_MGRS,
    max_patches_per_split: int = 800,
    max_pixels_per_patch: int = 1200,
    seed: int = 42,
) -> dict[str, Any]:
    """Load real MARIDA patches partitioned by strictly disjoint MGRS coastal regions."""
    root = marida_root or MARIDA_ROOT
    patches_dir = root / 'patches'
    splits_dir = root / 'splits'
    if not patches_dir.exists() or not splits_dir.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail='MARIDA dataset is not downloaded/extracted under data/datasets/marida.',
        )

    all_entries: list[str] = []
    for fname in ('train_X.txt', 'val_X.txt', 'test_X.txt'):
        sf = splits_dir / fname
        if sf.exists():
            all_entries.extend(
                line.strip() for line in sf.read_text(encoding='utf-8').splitlines() if line.strip()
            )

    train_entries: list[str] = []
    test_entries: list[str] = []
    for entry in all_entries:
        pref = entry if entry.startswith('S2_') else f'S2_{entry}'
        parts = pref.split('_')
        mgrs = parts[2] if len(parts) >= 3 else 'unknown'
        if mgrs in holdout_mgrs:
            test_entries.append(entry)
        else:
            train_entries.append(entry)

    rng = np.random.default_rng(seed)
    tr_split = _load_marida_entries(
        patches_dir=patches_dir,
        entries=train_entries,
        max_patches=max_patches_per_split,
        max_pixels_per_patch=max_pixels_per_patch,
        rng=rng,
    )
    te_split = _load_marida_entries(
        patches_dir=patches_dir,
        entries=test_entries,
        max_patches=max_patches_per_split,
        max_pixels_per_patch=max_pixels_per_patch,
        rng=rng,
    )
    overlap_mgrs = set(tr_split['mgrs_regions']).intersection(set(te_split['mgrs_regions']))
    overlap_scenes = set(tr_split['scenes']).intersection(set(te_split['scenes']))
    return {
        'dataset_id': 'marida',
        'domain_id': 'acolite_marida',
        'splits': {'train': tr_split, 'test': te_split},
        'scene_leakage_detected': len(overlap_scenes) > 0,
        'independent_geographic_test_achieved': len(te_split['mgrs_regions']) > 0 and len(overlap_mgrs) == 0,
        'note': (
            f'Strict MGRS geographic holdout evaluation. Held-out test MGRS tiles: {sorted(te_split["mgrs_regions"])}; '
            f'shared MGRS tiles: {sorted(overlap_mgrs)}.'
        ),
    }


def train_and_evaluate_baseline(
    *,
    model_type: str,
    X_train: np.ndarray,
    y_train: np.ndarray,
    X_eval: np.ndarray,
    y_eval: np.ndarray,
    dataset_id: str,
    split_metadata: dict[str, Any],
    seed: int = 42,
    hyperparameters: dict[str, Any] | None = None,
    db: Session | None = None,
) -> dict[str, Any]:
    """Train Random Forest or XGBoost, evaluate against baselines, save artifact + DB metadata."""
    if model_type not in ('random_forest', 'xgboost'):
        raise ValueError("model_type must be 'random_forest' or 'xgboost'.")
    if model_type == 'xgboost' and not XGBOOST_AVAILABLE:
        raise RuntimeError('XGBoost is not installed in the backend environment.')
    if len(X_train) == 0 or len(X_eval) == 0:
        raise ValueError('Training and evaluation arrays must be non-empty.')

    class_ids = sorted(int(c) for c in np.unique(y_train))
    if len(class_ids) < 2:
        raise ValueError('At least 2 distinct trainable classes are required.')

    hp = dict(hyperparameters or {})
    t0 = time.perf_counter()

    if model_type == 'random_forest':
        rf_params = {
            'n_estimators': int(hp.get('n_estimators', 150)),
            'max_depth': hp.get('max_depth', 16),
            'min_samples_leaf': int(hp.get('min_samples_leaf', 2)),
            'class_weight': hp.get('class_weight', 'balanced_subsample'),
            'random_state': seed,
            'n_jobs': -1,
        }
        clf: Any = RandomForestClassifier(**rf_params)
        clf.fit(X_train, y_train)
        used_params = rf_params
        y_pred = clf.predict(X_eval)
        y_prob = clf.predict_proba(X_eval)
        fi_raw = clf.feature_importances_
    else:
        # Map sparse class_ids to 0..K-1 for XGBClassifier
        id_to_idx = {cid: idx for idx, cid in enumerate(class_ids)}
        y_train_idx = np.array([id_to_idx[int(c)] for c in y_train], dtype=np.int32)
        sample_weights = compute_sample_weight('balanced', y_train_idx)
        xgb_params = {
            'n_estimators': int(hp.get('n_estimators', 150)),
            'max_depth': int(hp.get('max_depth', 6)),
            'learning_rate': float(hp.get('learning_rate', 0.08)),
            'subsample': float(hp.get('subsample', 0.8)),
            'colsample_bytree': float(hp.get('colsample_bytree', 0.8)),
            'random_state': seed,
            'eval_metric': 'mlogloss',
            'n_jobs': 4,
        }
        clf = XGBClassifier(**xgb_params)
        clf.fit(X_train, y_train_idx, sample_weight=sample_weights)
        used_params = xgb_params
        pred_idx = clf.predict(X_eval)
        y_pred = np.array([class_ids[int(i)] for i in pred_idx], dtype=np.int32)
        y_prob = clf.predict_proba(X_eval)
        fi_raw = clf.feature_importances_

    train_seconds = round(time.perf_counter() - t0, 3)
    majority_cid = int(Counter(y_train.tolist()).most_common(1)[0][0])

    eval_metrics = evaluate_predictions(
        y_true=y_eval,
        y_pred=y_pred,
        y_prob=y_prob,
        class_ids=class_ids,
        X_eval=X_eval,
        majority_class_id=majority_cid,
    )

    feature_importance = sorted(
        [
            {'feature': FEATURE_NAMES[i], 'importance': round(float(fi_raw[i]), 5)}
            for i in range(len(FEATURE_NAMES))
        ],
        key=lambda x: x['importance'],
        reverse=True,
    )

    ts_tag = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    model_id = f'{model_type}_{dataset_id}_{ts_tag}'
    out_dir = _model_dir(model_id)
    out_dir.mkdir(parents=True, exist_ok=True)

    joblib.dump(
        {
            'model': clf,
            'model_type': model_type,
            'class_ids': class_ids,
            'feature_names': list(FEATURE_NAMES),
        },
        out_dir / 'model.joblib',
    )

    metadata = {
        'model_id': model_id,
        'model_type': model_type,
        'dataset_id': dataset_id,
        'random_seed': seed,
        'feature_schema_version': FEATURE_SCHEMA_VERSION,
        'taxonomy_version': TAXONOMY_VERSION,
        'harmonization_version': HARMONIZATION_VERSION,
        'class_ids': class_ids,
        'class_names': [NORMALIZED_CLASSES[c]['name'] for c in class_ids],
        'hyperparameters': used_params,
        'training_sample_count': int(len(X_train)),
        'evaluation_sample_count': int(len(X_eval)),
        'training_duration_seconds': train_seconds,
        'trained_at_utc': datetime.now(timezone.utc).isoformat(),
        'split_metadata': split_metadata,
        'feature_importance': feature_importance,
        'evaluation': eval_metrics,
        'known_limitations': [
            'Sentinel-2 10m/20m resolution cannot identify individual plastic objects or polymer types.',
            'Raw probabilities are uncalibrated; abstention is recommended below 0.55 confidence.',
            'MARIDA uses ACOLITE surface reflectance; Sen2Cor L2A scenes represent a distinct atmospheric domain.',
        ],
    }

    (out_dir / 'metadata.json').write_text(json.dumps(metadata, indent=2), encoding='utf-8')
    (out_dir / 'evaluation.json').write_text(json.dumps(eval_metrics, indent=2), encoding='utf-8')
    (out_dir / 'evaluation.md').write_text(_render_eval_markdown(metadata), encoding='utf-8')

    if db is not None:
        existing = db.scalar(select(ModelVersion).where(ModelVersion.version_tag == model_id))
        if existing is None:
            mv = ModelVersion(
                name=f'REEFGUARD {model_type.replace("_", " ").title()} Baseline',
                version_tag=model_id,
                architecture=model_type,
                task_type='pixel_classification_baseline',
                description=f'Trained on {dataset_id} (feature schema {FEATURE_SCHEMA_VERSION})',
                metrics_json={
                    'macro_f1': eval_metrics['macro_f1'],
                    'balanced_accuracy': eval_metrics['balanced_accuracy'],
                    'accuracy': eval_metrics['accuracy'],
                    'dataset_id': dataset_id,
                    'feature_schema_version': FEATURE_SCHEMA_VERSION,
                },
                is_active=True,
            )
            db.add(mv)
            db.commit()

    return metadata


def _render_eval_markdown(meta: dict[str, Any]) -> str:
    ev = meta['evaluation']
    lines = [
        f"# REEFGUARD Baseline Evaluation — {meta['model_id']}",
        '',
        f"- **Model Type:** `{meta['model_type']}`",
        f"- **Dataset:** `{meta['dataset_id']}`",
        f"- **Feature Schema:** `{meta['feature_schema_version']}` · **Taxonomy:** `{meta['taxonomy_version']}`",
        f"- **Train / Eval Samples:** `{meta['training_sample_count']}` / `{meta['evaluation_sample_count']}`",
        f"- **Accuracy:** `{ev['accuracy']}` · **Balanced Accuracy:** `{ev['balanced_accuracy']}` · **Macro F1:** `{ev['macro_f1']}` · **Weighted F1:** `{ev['weighted_f1']}`",
        '',
        '## Baseline Comparison',
        f"- **Baselines:** `{ev.get('baselines')}`",
        '',
        '## Per-Class Metrics',
    ]
    for cname, stats in ev.get('per_class', {}).items():
        lines.append(
            f"- **{cname}**: P=`{stats['precision']}` R=`{stats['recall']}` F1=`{stats['f1']}` IoU=`{stats['iou']}` (support={stats['support']})"
        )
    return '\n'.join(lines) + '\n'


def list_saved_models() -> list[dict[str, Any]]:
    if not MODELS_DIR.exists():
        return []
    out: list[dict[str, Any]] = []
    for sub in sorted(MODELS_DIR.iterdir(), reverse=True):
        meta_path = sub / 'metadata.json'
        if sub.is_dir() and meta_path.exists():
            try:
                out.append(json.loads(meta_path.read_text(encoding='utf-8')))
            except Exception:
                continue
    return out


def get_saved_model(model_id: str) -> dict[str, Any]:
    meta_path = _model_dir(model_id) / 'metadata.json'
    if not meta_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Model '{model_id}' not found.",
        )
    return json.loads(meta_path.read_text(encoding='utf-8'))
