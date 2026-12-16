"""FastAPI endpoints for Milestone 3.7: Benchmark Datasets, Feature Prep & Baseline ML Models."""

from __future__ import annotations

import threading
from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import SessionLocal, get_db
from app.services.baseline_ml import (
    MARIDA_ROOT,
    MODELS_DIR,
    XGBOOST_AVAILABLE,
    get_saved_model,
    list_saved_models,
    load_marida_geographic_holdout,
    load_marida_pixel_dataset,
    train_and_evaluate_baseline,
)
from app.services.model_calibration import (
    CalibrationMethod,
    calibrate_saved_model,
    evaluate_cross_processor_sensitivity,
    evaluate_geographic_per_region,
)
from app.services.benchmark_taxonomy import NORMALIZED_CLASSES, TAXONOMY_VERSION, export_mapping_table
from app.services.dataset_preparation import (
    dataset_registry_service,
    render_quality_report_markdown,
    validate_and_prepare_samples,
)
from app.services.feature_engineering import get_feature_schema_metadata
from app.services.radiometric_harmonization import build_harmonization_report

router = APIRouter(tags=['Benchmarks & Baseline ML'])

_JOB_LOCK = threading.Lock()
_TRAINING_JOBS: dict[str, dict[str, Any]] = {}


class BenchmarkValidateSample(BaseModel):
    sample_id: str
    scene_id: str
    image_path: str
    mask_path: str | None = None
    source_dataset: str = 'marida'
    source_class: str = 'Marine Debris'
    sensor: str = 'Sentinel-2 MSI'
    geographic_region: str = 'Global'
    expected_bands: list[str] = Field(default_factory=list)
    present_bands: list[str] = Field(default_factory=list)


class BenchmarkValidateRequest(BaseModel):
    samples: list[BenchmarkValidateSample] = Field(default_factory=list)
    seed: int = Field(default=42, ge=0)


class TrainModelRequest(BaseModel):
    benchmark_id: str = 'marida'
    model_type: Literal['random_forest', 'xgboost'] = 'random_forest'
    split_strategy: Literal['official_scene', 'mgrs_geographic_holdout'] = 'mgrs_geographic_holdout'
    seed: int = Field(default=42, ge=0)
    max_patches_per_split: int = Field(default=800, ge=5, le=2000)
    max_pixels_per_patch: int = Field(default=1200, ge=50, le=5000)
    hyperparameters: dict[str, Any] = Field(default_factory=dict)


def _sanitize_dataset_entry(ds: dict[str, Any]) -> dict[str, Any]:
    cleaned = {k: v for k, v in ds.items() if k != 'local_path'}
    cleaned['acquired_locally'] = bool(ds.get('local_path')) or (
        ds.get('dataset_id') == 'marida' and (MARIDA_ROOT / 'patches').exists()
    )
    return cleaned


@router.get('/benchmarks', summary='List benchmark datasets, taxonomy & harmonization summary')
def list_benchmarks() -> dict[str, Any]:
    reg = dataset_registry_service.list_datasets()
    return {
        'version': reg['version'],
        'taxonomy_version': TAXONOMY_VERSION,
        'normalized_classes': NORMALIZED_CLASSES,
        'mapping_table': export_mapping_table(),
        'harmonization': build_harmonization_report(),
        'datasets': [_sanitize_dataset_entry(d) for d in reg['datasets']],
    }


@router.get('/benchmarks/{benchmark_id}', summary='Get benchmark dataset details')
def get_benchmark(benchmark_id: str) -> dict[str, Any]:
    ds = dataset_registry_service.get_dataset(benchmark_id)
    return _sanitize_dataset_entry(ds)


@router.get('/benchmarks/{benchmark_id}/quality', summary='Get benchmark dataset quality summary')
def get_benchmark_quality(benchmark_id: str) -> dict[str, Any]:
    ds = dataset_registry_service.get_dataset(benchmark_id)
    if benchmark_id == 'marida' and (MARIDA_ROOT / 'patches').exists():
        loaded = load_marida_pixel_dataset(max_patches_per_split=20, max_pixels_per_patch=400)
        splits = loaded['splits']
        return {
            'benchmark_id': benchmark_id,
            'status': 'verified_local_dataset',
            'domain_id': loaded['domain_id'],
            'scene_leakage_detected': loaded['scene_leakage_detected'],
            'independent_geographic_test_achieved': loaded['independent_geographic_test_achieved'],
            'note': loaded['note'],
            'splits': {
                k: {
                    'patches_sampled': v['patches_loaded'],
                    'scene_count': len(v['scenes']),
                    'mgrs_regions': v['mgrs_regions'],
                    'pixel_count': int(len(v['y'])),
                    'unmapped_or_excluded_pixels': v['unmapped_or_excluded_pixels'],
                    'class_distribution': v['class_counts'],
                }
                for k, v in splits.items()
            },
        }
    return {
        'benchmark_id': benchmark_id,
        'status': ds.get('download_status', 'not_downloaded'),
        'note': f"Benchmark '{benchmark_id}' is registered but not downloaded locally.",
        'splits': {},
    }


@router.post('/benchmarks/validate', summary='Validate benchmark sample pairs and generate quality report')
def validate_benchmark(payload: BenchmarkValidateRequest) -> dict[str, Any]:
    prepared = validate_and_prepare_samples(
        [s.model_dump() for s in payload.samples],
        seed=payload.seed,
    )
    sanitized_invalid = [
        {
            'sample_id': item.get('sample_id'),
            'scene_id': item.get('scene_id'),
            'validation_errors': item.get('validation_errors', []),
        }
        for item in prepared['invalid_samples']
    ]
    return {
        'report': prepared['report'],
        'markdown_report': render_quality_report_markdown(prepared['report']),
        'invalid_samples': sanitized_invalid,
    }


@router.post('/benchmarks/{benchmark_id}/prepare-features', summary='Inspect/prepare feature schema for benchmark')
def prepare_benchmark_features(benchmark_id: str) -> dict[str, Any]:
    dataset_registry_service.get_dataset(benchmark_id)
    schema = get_feature_schema_metadata()
    if benchmark_id == 'marida' and (MARIDA_ROOT / 'patches').exists():
        loaded = load_marida_pixel_dataset(max_patches_per_split=15, max_pixels_per_patch=300)
        return {
            'benchmark_id': benchmark_id,
            'status': 'ready',
            'feature_schema': schema,
            'harmonization': build_harmonization_report(),
            'sampled_splits': {
                k: {
                    'pixel_count': int(len(v['y'])),
                    'patches_loaded': v['patches_loaded'],
                    'class_distribution': v['class_counts'],
                }
                for k, v in loaded['splits'].items()
            },
        }
    return {
        'benchmark_id': benchmark_id,
        'status': 'dataset_not_downloaded',
        'feature_schema': schema,
        'harmonization': build_harmonization_report(),
    }


@router.get('/benchmarks/{benchmark_id}/features', summary='Get feature schema definition for benchmark')
def get_benchmark_features(benchmark_id: str) -> dict[str, Any]:
    dataset_registry_service.get_dataset(benchmark_id)
    return {
        'benchmark_id': benchmark_id,
        **get_feature_schema_metadata(),
    }


def _run_training_job(job_key: str, req: TrainModelRequest) -> None:
    db = SessionLocal()
    try:
        if req.split_strategy == 'mgrs_geographic_holdout':
            loaded = load_marida_geographic_holdout(
                max_patches_per_split=req.max_patches_per_split,
                max_pixels_per_patch=req.max_pixels_per_patch,
                seed=req.seed,
            )
        else:
            loaded = load_marida_pixel_dataset(
                max_patches_per_split=req.max_patches_per_split,
                max_pixels_per_patch=req.max_pixels_per_patch,
                seed=req.seed,
            )
        tr = loaded['splits'].get('train') or {}
        te = loaded['splits'].get('test') or loaded['splits'].get('val') or {}
        meta = train_and_evaluate_baseline(
            model_type=req.model_type,
            X_train=tr['X'],
            y_train=tr['y'],
            X_eval=te['X'],
            y_eval=te['y'],
            dataset_id=req.benchmark_id,
            split_metadata={
                'train_scenes': tr.get('scenes', []),
                'eval_scenes': te.get('scenes', []),
                'train_mgrs_regions': tr.get('mgrs_regions', []),
                'eval_mgrs_regions': te.get('mgrs_regions', []),
                'scene_leakage_detected': loaded['scene_leakage_detected'],
                'independent_geographic_test_achieved': loaded['independent_geographic_test_achieved'],
                'note': loaded['note'],
            },
            seed=req.seed,
            hyperparameters=req.hyperparameters,
            db=db,
        )
        with _JOB_LOCK:
            _TRAINING_JOBS[job_key] = {
                'status': 'completed',
                'model_id': meta['model_id'],
                'completed_at_utc': datetime.now(timezone.utc).isoformat(),
            }
    except Exception as exc:
        with _JOB_LOCK:
            _TRAINING_JOBS[job_key] = {
                'status': 'failed',
                'error': str(exc),
                'completed_at_utc': datetime.now(timezone.utc).isoformat(),
            }
    finally:
        db.close()


@router.post('/models/train', status_code=status.HTTP_202_ACCEPTED, summary='Queue baseline ML training job')
def train_model(
    payload: TrainModelRequest,
    background_tasks: BackgroundTasks,
) -> dict[str, Any]:
    if payload.benchmark_id != 'marida' or not (MARIDA_ROOT / 'patches').exists():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Benchmark '{payload.benchmark_id}' is not available locally for training.",
        )
    if payload.model_type == 'xgboost' and not XGBOOST_AVAILABLE:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail='XGBoost is not installed in the backend environment.',
        )

    job_key = f'{payload.benchmark_id}:{payload.model_type}'
    with _JOB_LOCK:
        existing = _TRAINING_JOBS.get(job_key)
        if existing and existing.get('status') == 'running':
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Training job '{job_key}' is already running.",
            )
        _TRAINING_JOBS[job_key] = {
            'status': 'running',
            'started_at_utc': datetime.now(timezone.utc).isoformat(),
        }

    background_tasks.add_task(_run_training_job, job_key, payload)
    return {
        'job_key': job_key,
        'status': 'running',
        'benchmark_id': payload.benchmark_id,
        'model_type': payload.model_type,
    }


@router.get('/models', summary='List trained baseline ML models and job statuses')
def list_models() -> dict[str, Any]:
    return {
        'xgboost_available': XGBOOST_AVAILABLE,
        'jobs': dict(_TRAINING_JOBS),
        'models': list_saved_models(),
    }


@router.get('/models/{model_id}', summary='Get metadata for a trained baseline model')
def get_model(model_id: str) -> dict[str, Any]:
    return get_saved_model(model_id)


@router.post('/models/{model_id}/evaluate', summary='Return or refresh evaluation report for a model')
def evaluate_model_endpoint(
    model_id: str,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _ = db
    meta = get_saved_model(model_id)
    return {
        'model_id': model_id,
        'status': 'completed',
        'evaluation': meta.get('evaluation'),
    }


@router.get('/models/{model_id}/evaluation', summary='Get evaluation metrics and confusion matrix for a model')
def get_model_evaluation(model_id: str) -> dict[str, Any]:
    meta = get_saved_model(model_id)
    return {
        'model_id': model_id,
        'model_type': meta.get('model_type'),
        'dataset_id': meta.get('dataset_id'),
        'feature_schema_version': meta.get('feature_schema_version'),
        'split_metadata': meta.get('split_metadata'),
        'feature_importance': meta.get('feature_importance'),
        'known_limitations': meta.get('known_limitations'),
        'evaluation': meta.get('evaluation'),
    }


class CalibrateModelRequest(BaseModel):
    method: CalibrationMethod = 'sigmoid'
    seed: int = Field(default=42, ge=0)


@router.post('/models/{model_id}/calibrate', summary='Fit post-hoc probability calibration on scene-disjoint validation data')
def calibrate_model_endpoint(
    model_id: str,
    payload: CalibrateModelRequest = CalibrateModelRequest(),
) -> dict[str, Any]:
    return calibrate_saved_model(model_id, method=payload.method, seed=payload.seed)


@router.get('/models/{model_id}/calibration', summary='Get latest calibration report for a model')
def get_model_calibration(model_id: str) -> dict[str, Any]:
    get_saved_model(model_id)
    cal_path = MODELS_DIR / model_id / 'calibration_latest.json'
    if not cal_path.exists():
        return {'model_id': model_id, 'is_calibrated': False, 'status': 'not_calibrated'}
    import json

    return json.loads(cal_path.read_text(encoding='utf-8'))


@router.post('/models/{model_id}/evaluate-geographic', summary='Evaluate model per held-out MGRS coastal region')
def evaluate_model_geographic(model_id: str) -> dict[str, Any]:
    return evaluate_geographic_per_region(model_id)


@router.post('/models/{model_id}/evaluate-cross-domain', summary='Evaluate ACOLITE vs Sen2Cor cross-processor sensitivity')
def evaluate_model_cross_domain(
    model_id: str,
    coastal_scene_id: str = 'S2C_MSIL2A_20261210T050211_N0513_R119_T44QPD_20261210T075744',
) -> dict[str, Any]:
    return evaluate_cross_processor_sensitivity(model_id, coastal_scene_id=coastal_scene_id)


@router.get('/models/{model_id}/generalization', summary='Get combined geographic and cross-domain generalization report')
def get_model_generalization(model_id: str) -> dict[str, Any]:
    import json

    get_saved_model(model_id)
    mdir = MODELS_DIR / model_id
    geo_p = mdir / 'geographic_breakdown.json'
    cd_p = mdir / 'cross_domain_sensitivity.json'
    cal_p = mdir / 'calibration_latest.json'
    return {
        'model_id': model_id,
        'geographic': json.loads(geo_p.read_text(encoding='utf-8')) if geo_p.exists() else None,
        'cross_domain': json.loads(cd_p.read_text(encoding='utf-8')) if cd_p.exists() else None,
        'calibration': json.loads(cal_p.read_text(encoding='utf-8')) if cal_p.exists() else None,
    }
