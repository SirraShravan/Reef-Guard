"""Phases 3.8.5–3.8.7: Domain-aware, uncertainty-aware coastal Sentinel-2 inference & artifacts."""

from __future__ import annotations

import json
import math
import os
import threading
import time
import zlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import rasterio
from fastapi import HTTPException, status
from rasterio.warp import transform_bounds
from rasterio.windows import Window
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.models.satellite_scene import SatelliteScene
from app.repositories.scene_repo import SceneRepository
from app.services.baseline_ml import MODELS_DIR, get_saved_model
from app.services.benchmark_taxonomy import TAXONOMY_VERSION
from app.services.feature_engineering import (
    FEATURE_NAMES,
    FEATURE_SCHEMA_VERSION,
    extract_pixel_feature_matrix,
)
from app.services.model_calibration import _predict_raw_proba
from app.services.radiometric_harmonization import harmonize_reflectance_array
from app.services.spectral_processing import (
    OUTPUT_NODATA,
    _encode_rgba_png,
    _get_processed_root,
    _get_satellite_root,
    _sanitize_segment,
    resolve_reflectance_scaling,
)

# Explicit mapping from normalized model class IDs to 7 REEFGUARD display states
DISPLAY_STATES: dict[int, str] = {
    0: 'excluded_nodata',
    1: 'potential_debris_like',
    2: 'other_floating_material',
    3: 'natural_floating_material',
    4: 'environmental_lookalike',
    5: 'ambiguous',
    6: 'insufficient_evidence',
    7: 'out_of_domain',
}

MODEL_CLASS_TO_DISPLAY_STATE: dict[int, int] = {
    0: 1,  # plastic_like_debris -> potential_debris_like
    1: 2,  # other_floating_anthropogenic -> other_floating_material
    2: 3,  # seaweed_sargassum_vegetation -> natural_floating_material
    3: 3,  # other_natural_floating -> natural_floating_material
    4: 4,  # foam_surface_features -> environmental_lookalike
    5: 4,  # turbid_sediment_water -> environmental_lookalike
    6: 4,  # water_background -> environmental_lookalike
    7: 5,  # unknown_uncertain -> ambiguous
}

_WINDOW_SIZE = 1024
_INFERENCE_LOCK = threading.Lock()
_ACTIVE_INFERENCE_JOBS: set[tuple[str, str]] = set()
_scene_repo = SceneRepository()


class CoastalInferenceError(HTTPException):
    def __init__(self, detail: str, code: int = status.HTTP_422_UNPROCESSABLE_CONTENT) -> None:
        super().__init__(status_code=code, detail=detail)


def classify_with_uncertainty(
    probs: np.ndarray,
    class_ids: list[int],
    *,
    abstention_threshold: float = 0.55,
    max_entropy: float = 0.85,
    min_margin: float = 0.10,
    out_of_domain_mask: np.ndarray | None = None,
) -> dict[str, np.ndarray]:
    """Apply probability, normalized-entropy, margin, and OOD abstention rules."""
    n = probs.shape[0]
    k = max(2, probs.shape[1])
    eps = np.clip(probs, 1e-9, 1.0)
    eps = eps / np.sum(eps, axis=1, keepdims=True)

    sorted_p = np.sort(eps, axis=1)
    max_p = sorted_p[:, -1]
    second_p = sorted_p[:, -2] if eps.shape[1] >= 2 else np.zeros(n, dtype=np.float64)
    margin = max_p - second_p
    norm_entropy = -np.sum(eps * np.log(eps), axis=1) / math.log(k)

    arg_idx = np.argmax(eps, axis=1)
    raw_cls = np.array([class_ids[int(i)] for i in arg_idx], dtype=np.int32)

    abstain_uncertain = (max_p < abstention_threshold) | (norm_entropy > max_entropy) | (margin < min_margin)
    display_state = np.array([MODEL_CLASS_TO_DISPLAY_STATE.get(int(c), 5) for c in raw_cls], dtype=np.uint8)
    display_state[abstain_uncertain] = 5  # ambiguous
    abstained = abstain_uncertain.copy()

    if out_of_domain_mask is not None and np.any(out_of_domain_mask):
        display_state[out_of_domain_mask] = 7  # out_of_domain
        abstained |= out_of_domain_mask

    col0 = class_ids.index(0) if 0 in class_ids else None
    plastic_score = eps[:, col0].astype(np.float32) if col0 is not None else np.zeros(n, dtype=np.float32)

    return {
        'display_state': display_state,
        'abstained': abstained.astype(np.uint8),
        'plastic_score': plastic_score,
        'entropy': norm_entropy.astype(np.float32),
        'max_prob': max_p.astype(np.float32),
    }


def _resolve_scene_rasters(scene: SatelliteScene) -> dict[str, Path]:
    sat_dir = _get_satellite_root() / _sanitize_segment(scene.scene_identifier)
    proc_dir = _get_processed_root() / _sanitize_segment(scene.scene_identifier)

    def _pick(name_short: str, name_long: str) -> Path:
        p1 = sat_dir / name_short
        p2 = sat_dir / name_long
        return p1 if p1.exists() else p2

    paths = {
        'B02': _pick('B02.jp2', 'B02_10m.jp2'),
        'B03': _pick('B03.jp2', 'B03_10m.jp2'),
        'B04': _pick('B04.jp2', 'B04_10m.jp2'),
        'B08': _pick('B08.jp2', 'B08_10m.jp2'),
        'B06': proc_dir / 'aligned' / 'B06_aligned_10m.tif',
        'B11': proc_dir / 'aligned' / 'B11_aligned_10m.tif',
        'WATER_MASK': proc_dir / 'masks' / 'water_mask.tif',
        'CLOUD_MASK': proc_dir / 'masks' / 'cloud_mask.tif',
    }
    missing = [k for k in ('B02', 'B03', 'B04', 'B08', 'B06', 'B11', 'WATER_MASK') if not paths[k].exists()]
    if missing:
        raise CoastalInferenceError(
            f'Missing required coastal inference inputs: {", ".join(missing)}. '
            'Ensure 10m bands, aligned 20m B06/B11, and water_mask.tif are generated first.'
        )
    return paths


def _validate_model_compatibility(model_meta: dict[str, Any], bundle: dict[str, Any]) -> None:
    if model_meta.get('feature_schema_version') != FEATURE_SCHEMA_VERSION:
        raise CoastalInferenceError(
            f"Incompatible feature schema version: model={model_meta.get('feature_schema_version')}, expected={FEATURE_SCHEMA_VERSION}."
        )
    if model_meta.get('taxonomy_version') != TAXONOMY_VERSION:
        raise CoastalInferenceError(
            f"Incompatible taxonomy version: model={model_meta.get('taxonomy_version')}, expected={TAXONOMY_VERSION}."
        )
    if list(bundle.get('feature_names') or []) != list(FEATURE_NAMES):
        raise CoastalInferenceError('Model feature ordering does not match current 15-feature schema.')


def _render_prediction_preview_png(
    state_grid: np.ndarray,
    *,
    width: int,
    height: int,
    max_dim: int = 900,
) -> bytes:
    step = max(1, math.ceil(max(width, height) / max_dim))
    sub = state_grid[::step, ::step]
    sh, sw = sub.shape
    rgba = np.zeros((sh, sw, 4), dtype=np.uint8)
    # 1: potential_debris_like (amber/red)
    m1 = sub == 1
    rgba[m1] = [239, 68, 68, 225]
    # 2: other_floating_material (orange)
    m2 = sub == 2
    rgba[m2] = [249, 115, 22, 210]
    # 3: natural_floating_material (emerald green)
    m3 = sub == 3
    rgba[m3] = [16, 185, 129, 200]
    # 4: environmental_lookalike / water (subtle slate-blue)
    m4 = sub == 4
    rgba[m4] = [30, 64, 175, 70]
    # 5: ambiguous (yellow)
    m5 = sub == 5
    rgba[m5] = [250, 204, 21, 180]
    # 6: insufficient_evidence / 7: out_of_domain (violet)
    m7 = (sub == 6) | (sub == 7)
    rgba[m7] = [168, 85, 247, 150]
    return _encode_rgba_png(rgba)


def run_coastal_inference(
    db: Session,
    *,
    scene_id: str,
    model_id: str,
    abstention_threshold: float = 0.55,
    max_entropy: float = 0.85,
    min_margin: float = 0.10,
    allow_cross_processor: bool = True,
    use_calibrated: bool = False,
) -> dict[str, Any]:
    """Execute windowed, uncertainty-aware inference on a processed Sentinel-2 scene."""
    scene = _scene_repo.get_by_id_or_identifier(db, scene_id)
    if scene is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Scene '{scene_id}' not found.")

    job_key = (scene.scene_identifier, model_id)
    with _INFERENCE_LOCK:
        if job_key in _ACTIVE_INFERENCE_JOBS:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Inference job already running for scene '{scene.scene_identifier}' and model '{model_id}'.",
            )
        _ACTIVE_INFERENCE_JOBS.add(job_key)

    try:
        t0 = time.perf_counter()
        model_meta = get_saved_model(model_id)
        model_dir = MODELS_DIR / model_id
        bundle = joblib.load(model_dir / 'model.joblib')
        _validate_model_compatibility(model_meta, bundle)
        class_ids: list[int] = list(bundle['class_ids'])

        calibrator = None
        cal_method_used = None
        if use_calibrated:
            cal_path = model_dir / 'calibrator_sigmoid.joblib'
            if cal_path.exists():
                cal_obj = joblib.load(cal_path)
                calibrator = cal_obj['calibrator']
                cal_method_used = str(cal_obj.get('method', 'sigmoid'))

        paths = _resolve_scene_rasters(scene)
        with rasterio.open(paths['B02']) as _s2_tmp:
            sample_dtype = str(_s2_tmp.dtypes[0])
        scaling_info = resolve_reflectance_scaling(
            scene.scene_identifier,
            scene.metadata_json or {},
            sample_dtype,
        )
        scale_val = float(scaling_info.quantification_value or 10000.0)
        offset_val = float(
            scaling_info.boa_add_offset
            if scaling_info.boa_add_offset is not None
            else -1000.0
        )

        prediction_id = f"pred_{model_meta['model_type']}_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
        out_dir = _get_processed_root() / _sanitize_segment(scene.scene_identifier) / 'predictions' / prediction_id
        out_dir.mkdir(parents=True, exist_ok=True)

        cls_out = out_dir / 'PREDICTED_CLASSES.tif'
        score_out = out_dir / 'PLASTIC_LIKE_SCORE.tif'
        ent_out = out_dir / 'PREDICTION_ENTROPY.tif'
        abs_out = out_dir / 'ABSTENTION_MASK.tif'
        qf_out = out_dir / 'PREDICTION_QUALITY_FLAGS.tif'
        preview_out = out_dir / 'prediction_preview.png'

        state_counts = {name: 0 for name in DISPLAY_STATES.values()}
        accepted_pixels = 0
        abstained_pixels = 0
        water_pixels_evaluated = 0
        total_pixels = 0

        with (
            rasterio.open(paths['B02']) as s2,
            rasterio.open(paths['B03']) as s3,
            rasterio.open(paths['B04']) as s4,
            rasterio.open(paths['B08']) as s8,
            rasterio.open(paths['B06']) as s6,
            rasterio.open(paths['B11']) as s11,
            rasterio.open(paths['WATER_MASK']) as swm,
        ):
            for label, ds in (('B03', s3), ('B04', s4), ('B08', s8), ('B06', s6), ('B11', s11), ('WATER_MASK', swm)):
                if ds.crs != s2.crs or (ds.width, ds.height) != (s2.width, s2.height):
                    raise CoastalInferenceError(f'Raster grid/CRS mismatch between B02 and {label}.')

            wgs84_bounds_tuple = transform_bounds(s2.crs, 'EPSG:4326', *s2.bounds, densify_pts=21)
            wgs84_bounds = {
                'left': round(float(wgs84_bounds_tuple[0]), 6),
                'bottom': round(float(wgs84_bounds_tuple[1]), 6),
                'right': round(float(wgs84_bounds_tuple[2]), 6),
                'top': round(float(wgs84_bounds_tuple[3]), 6),
            }

            base_profile = {
                'driver': 'GTiff',
                'width': s2.width,
                'height': s2.height,
                'count': 1,
                'crs': s2.crs,
                'transform': s2.transform,
                'compress': 'deflate',
                'tiled': True,
                'blockxsize': 256,
                'blockysize': 256,
            }

            full_preview_grid = np.zeros((s2.height, s2.width), dtype=np.uint8)
            cloud_ds = rasterio.open(paths['CLOUD_MASK']) if paths['CLOUD_MASK'].exists() else None
            try:
                with (
                    rasterio.open(cls_out, 'w', dtype='uint8', nodata=0, **base_profile) as dst_cls,
                    rasterio.open(score_out, 'w', dtype='float32', nodata=OUTPUT_NODATA, **base_profile) as dst_score,
                    rasterio.open(ent_out, 'w', dtype='float32', nodata=OUTPUT_NODATA, **base_profile) as dst_ent,
                    rasterio.open(abs_out, 'w', dtype='uint8', nodata=255, **base_profile) as dst_abs,
                    rasterio.open(qf_out, 'w', dtype='uint8', nodata=0, **base_profile) as dst_qf,
                ):
                    for row_off in range(0, s2.height, _WINDOW_SIZE):
                        win_h = min(_WINDOW_SIZE, s2.height - row_off)
                        for col_off in range(0, s2.width, _WINDOW_SIZE):
                            win_w = min(_WINDOW_SIZE, s2.width - col_off)
                            win = Window(col_off, row_off, win_w, win_h)
                            total_pixels += win_h * win_w

                            wm_arr = swm.read(1, window=win)
                            water_mask = wm_arr == 1

                            cls_win = np.zeros((win_h, win_w), dtype=np.uint8)
                            score_win = np.full((win_h, win_w), OUTPUT_NODATA, dtype=np.float32)
                            ent_win = np.full((win_h, win_w), OUTPUT_NODATA, dtype=np.float32)
                            abs_win = np.full((win_h, win_w), 255, dtype=np.uint8)
                            qf_win = np.zeros((win_h, win_w), dtype=np.uint8)

                            if np.any(water_mask):
                                if cloud_ds is not None:
                                    cm_arr = cloud_ds.read(1, window=win)
                                    # 0=clear/water preserved in cloud_mask.tif; >1 often masked
                                    clear_water = water_mask & (cm_arr != 2) & (cm_arr != 3)
                                else:
                                    clear_water = water_mask

                                b02, _ = harmonize_reflectance_array(
                                    s2.read(1, window=win), domain_id='sen2cor_cdse_l2a', scale_factor=scale_val, baseline_offset=offset_val
                                )
                                b03, _ = harmonize_reflectance_array(
                                    s3.read(1, window=win), domain_id='sen2cor_cdse_l2a', scale_factor=scale_val, baseline_offset=offset_val
                                )
                                b04, _ = harmonize_reflectance_array(
                                    s4.read(1, window=win), domain_id='sen2cor_cdse_l2a', scale_factor=scale_val, baseline_offset=offset_val
                                )
                                b06, _ = harmonize_reflectance_array(
                                    s6.read(1, window=win), domain_id='sen2cor_cdse_l2a', scale_factor=scale_val, baseline_offset=offset_val
                                )
                                b08, _ = harmonize_reflectance_array(
                                    s8.read(1, window=win), domain_id='sen2cor_cdse_l2a', scale_factor=scale_val, baseline_offset=offset_val
                                )
                                b11, _ = harmonize_reflectance_array(
                                    s11.read(1, window=win), domain_id='sen2cor_cdse_l2a', scale_factor=scale_val, baseline_offset=offset_val
                                )

                                X_win, valid_mask = extract_pixel_feature_matrix(
                                    b02=b02, b03=b03, b04=b04, b06=b06, b08=b08, b11=b11, mask=clear_water
                                )
                                invalid_water = water_mask & ~valid_mask
                                cls_win[invalid_water] = 6  # insufficient_evidence
                                qf_win[invalid_water] = 5

                                if len(X_win) > 0:
                                    water_pixels_evaluated += int(len(X_win))
                                    probs = _predict_raw_proba(bundle, X_win)
                                    if calibrator is not None:
                                        probs = calibrator.transform(probs)

                                    # Out-of-domain guard: strict cross-processor block or extreme unphysical reflectance
                                    ood_mask = np.zeros(len(X_win), dtype=bool)
                                    if not allow_cross_processor:
                                        ood_mask[:] = True
                                    else:
                                        # Flag extreme out-of-range reflectance (> 0.85 on water)
                                        ood_mask = np.any(X_win[:, :6] > 0.85, axis=1)

                                    unc = classify_with_uncertainty(
                                        probs,
                                        class_ids,
                                        abstention_threshold=abstention_threshold,
                                        max_entropy=max_entropy,
                                        min_margin=min_margin,
                                        out_of_domain_mask=ood_mask,
                                    )
                                    cls_win[valid_mask] = unc['display_state']
                                    score_win[valid_mask] = unc['plastic_score']
                                    ent_win[valid_mask] = unc['entropy']
                                    abs_win[valid_mask] = unc['abstained']

                                    n_abs = int(np.sum(unc['abstained'] == 1))
                                    abstained_pixels += n_abs
                                    accepted_pixels += int(len(X_win) - n_abs)

                                    qf_vals = np.where(unc['abstained'] == 1, np.uint8(3), np.uint8(2))
                                    qf_win[valid_mask] = qf_vals

                            vals, cnts = np.unique(cls_win, return_counts=True)
                            for v, c in zip(vals, cnts):
                                st_name = DISPLAY_STATES.get(int(v), 'excluded_nodata')
                                state_counts[st_name] = state_counts.get(st_name, 0) + int(c)

                            full_preview_grid[row_off : row_off + win_h, col_off : col_off + win_w] = cls_win
                            dst_cls.write(cls_win, 1, window=win)
                            dst_score.write(score_win, 1, window=win)
                            dst_ent.write(ent_win, 1, window=win)
                            dst_abs.write(abs_win, 1, window=win)
                            dst_qf.write(qf_win, 1, window=win)
            finally:
                if cloud_ds is not None:
                    cloud_ds.close()

            png_bytes = _render_prediction_preview_png(full_preview_grid, width=s2.width, height=s2.height)
            preview_out.write_bytes(png_bytes)

        duration_s = round(time.perf_counter() - t0, 2)
        coverage = round(accepted_pixels / water_pixels_evaluated, 4) if water_pixels_evaluated > 0 else 0.0
        abstention_rate = round(abstained_pixels / water_pixels_evaluated, 4) if water_pixels_evaluated > 0 else 0.0

        summary = {
            'prediction_id': prediction_id,
            'scene_id': str(scene.id),
            'scene_identifier': scene.scene_identifier,
            'model_id': model_id,
            'model_type': model_meta['model_type'],
            'status': 'completed',
            'is_experimental_model_output': True,
            'is_confirmed_detection': False,
            'requires_human_verification': True,
            'calibration_status': f'CALIBRATED ({cal_method_used})' if calibrator is not None else 'UNCALIBRATED',
            'domain_status': 'CROSS_PROCESSOR_SEN2COR_VS_ACOLITE' if allow_cross_processor else 'OUT_OF_DOMAIN',
            'feature_schema_version': FEATURE_SCHEMA_VERSION,
            'taxonomy_version': TAXONOMY_VERSION,
            'thresholds': {
                'abstention_threshold': abstention_threshold,
                'max_entropy': max_entropy,
                'min_margin': min_margin,
            },
            'total_pixels': total_pixels,
            'water_pixels_evaluated': water_pixels_evaluated,
            'accepted_pixels': accepted_pixels,
            'abstained_pixels': abstained_pixels,
            'coverage': coverage,
            'abstention_rate': abstention_rate,
            'state_counts': state_counts,
            'wgs84_bounds': wgs84_bounds,
            'preview_url': f'/api/scenes/{scene.scene_identifier}/predictions/{prediction_id}/preview.png',
            'processing_duration_seconds': duration_s,
            'created_at_utc': datetime.now(timezone.utc).isoformat(),
            'disclaimer': (
                'EXPERIMENTAL MODEL OUTPUT — NOT A CONFIRMED PLASTIC DETECTION. '
                'Model was trained on MARIDA (ACOLITE) and applied to Sen2Cor L2A coastal imagery. '
                'Requires human verification and field/in-situ validation.'
            ),
        }

        (out_dir / 'prediction_summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
        (out_dir / 'prediction_metadata.json').write_text(
            json.dumps(
                {
                    'prediction_id': prediction_id,
                    'model_metadata': {k: v for k, v in model_meta.items() if k != 'split_metadata'},
                    'reflectance_scaling': scaling_info.model_dump(),
                    'artifacts': [
                        'PREDICTED_CLASSES.tif',
                        'PLASTIC_LIKE_SCORE.tif',
                        'PREDICTION_ENTROPY.tif',
                        'ABSTENTION_MASK.tif',
                        'PREDICTION_QUALITY_FLAGS.tif',
                        'prediction_preview.png',
                    ],
                },
                indent=2,
            ),
            encoding='utf-8',
        )

        meta = dict(scene.metadata_json or {})
        preds = dict(meta.get('predictions') or {})
        preds[prediction_id] = summary
        meta['predictions'] = preds
        scene.metadata_json = meta
        flag_modified(scene, 'metadata_json')
        db.commit()
        return summary
    finally:
        with _INFERENCE_LOCK:
            _ACTIVE_INFERENCE_JOBS.discard(job_key)


def list_scene_predictions(db: Session, *, scene_id: str) -> dict[str, Any]:
    scene = _scene_repo.get_by_id_or_identifier(db, scene_id)
    if scene is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Scene '{scene_id}' not found.")
    preds = dict((scene.metadata_json or {}).get('predictions') or {})
    items = sorted(preds.values(), key=lambda x: str(x.get('created_at_utc') or ''), reverse=True)
    return {
        'scene_id': str(scene.id),
        'scene_identifier': scene.scene_identifier,
        'count': len(items),
        'predictions': items,
    }


def get_scene_prediction(db: Session, *, scene_id: str, prediction_id: str) -> dict[str, Any]:
    scene = _scene_repo.get_by_id_or_identifier(db, scene_id)
    if scene is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Scene '{scene_id}' not found.")
    preds = dict((scene.metadata_json or {}).get('predictions') or {})
    item = preds.get(prediction_id)
    if item is None:
        sum_path = (
            _get_processed_root()
            / _sanitize_segment(scene.scene_identifier)
            / 'predictions'
            / _sanitize_segment(prediction_id)
            / 'prediction_summary.json'
        )
        if not sum_path.exists():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Prediction '{prediction_id}' not found for scene '{scene.scene_identifier}'.",
            )
        item = json.loads(sum_path.read_text(encoding='utf-8'))
    return item


def get_prediction_preview_path(db: Session, *, scene_id: str, prediction_id: str) -> Path:
    scene = _scene_repo.get_by_id_or_identifier(db, scene_id)
    if scene is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Scene '{scene_id}' not found.")
    preview_path = (
        _get_processed_root()
        / _sanitize_segment(scene.scene_identifier)
        / 'predictions'
        / _sanitize_segment(prediction_id)
        / 'prediction_preview.png'
    )
    if not preview_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Prediction preview not found for '{prediction_id}'.",
        )
    return preview_path
