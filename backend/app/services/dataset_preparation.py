"""Public dataset registry, label mapping, leakage-resistant preparation, and quality reporting."""

from __future__ import annotations

import hashlib
import json
import random
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import rasterio
from fastapi import HTTPException, status
from shapely.geometry import shape

DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parents[2] / 'data' / 'datasets' / 'dataset_registry.json'
)

REEFGUARD_CLASSES: tuple[str, ...] = (
    'plastic_like_floating_material',
    'floating_vegetation',
    'seaweed_sargassum',
    'foam_like_surface',
    'other_floating_material',
    'water_background',
    'uncertain_unknown',
    'unmapped',
)


@dataclass(frozen=True)
class LabelMappingRule:
    source_dataset: str
    source_class: str
    reefguard_class: str
    mapping_confidence: str  # high | medium | low | excluded
    notes: str


LABEL_MAPPING_TABLE: tuple[LabelMappingRule, ...] = (
    # MARIDA
    LabelMappingRule('marida', 'Marine Debris', 'plastic_like_floating_material', 'medium', 'MARIDA Marine Debris includes mixed anthropogenic floating litter; not single-polymer confirmed.'),
    LabelMappingRule('marida', 'Dense Sargassum', 'seaweed_sargassum', 'high', 'Macroalgae aggregation.'),
    LabelMappingRule('marida', 'Sparse Sargassum', 'seaweed_sargassum', 'high', 'Sparse macroalgae.'),
    LabelMappingRule('marida', 'Natural Organic Material', 'floating_vegetation', 'high', 'Natural floating plant/woody material.'),
    LabelMappingRule('marida', 'Foam', 'foam_like_surface', 'high', 'Sea foam / breaking wave foam.'),
    LabelMappingRule('marida', 'Marine Water', 'water_background', 'high', 'Open marine water.'),
    LabelMappingRule('marida', 'Sediment-Laden Water', 'water_background', 'medium', 'Turbid/sediment-rich background water.'),
    LabelMappingRule('marida', 'Turbid Water', 'water_background', 'medium', 'Turbid water background.'),
    LabelMappingRule('marida', 'Shallow Water', 'water_background', 'medium', 'Shallow coastal water background.'),
    LabelMappingRule('marida', 'Waves', 'water_background', 'medium', 'Wave/sun-glint water surface.'),
    LabelMappingRule('marida', 'Wakes', 'water_background', 'medium', 'Vessel wake water surface.'),
    LabelMappingRule('marida', 'Mixed Water', 'uncertain_unknown', 'low', 'Mixed spectral water pixels; preserved as uncertain.'),
    LabelMappingRule('marida', 'Ship', 'unmapped', 'excluded', 'Non-debris anthropogenic vessel.'),
    LabelMappingRule('marida', 'Clouds', 'unmapped', 'excluded', 'Atmospheric cloud mask class.'),
    LabelMappingRule('marida', 'Cloud Shadows', 'unmapped', 'excluded', 'Cloud shadow mask class.'),
    # MADOS
    LabelMappingRule('mados', 'Marine Debris', 'plastic_like_floating_material', 'medium', 'Mixed floating marine debris.'),
    LabelMappingRule('mados', 'Sargassum', 'seaweed_sargassum', 'high', 'Sargassum macroalgae.'),
    LabelMappingRule('mados', 'Natural Organic Material', 'floating_vegetation', 'high', 'Natural floating organic debris.'),
    LabelMappingRule('mados', 'Foam', 'foam_like_surface', 'high', 'Surface foam.'),
    LabelMappingRule('mados', 'Marine Water', 'water_background', 'high', 'Open marine water.'),
    LabelMappingRule('mados', 'Turbid Water', 'water_background', 'medium', 'Turbid background water.'),
    LabelMappingRule('mados', 'Sediment-Laden Water', 'water_background', 'medium', 'Sediment-laden background water.'),
    LabelMappingRule('mados', 'Ships', 'unmapped', 'excluded', 'Vessel object.'),
    LabelMappingRule('mados', 'Wakes', 'water_background', 'medium', 'Vessel wake.'),
    LabelMappingRule('mados', 'Clouds', 'unmapped', 'excluded', 'Cloud mask class.'),
    LabelMappingRule('mados', 'Cloud Shadows', 'unmapped', 'excluded', 'Shadow mask class.'),
    # FloatingObjects
    LabelMappingRule('floating_objects', 'Floating Object', 'other_floating_material', 'low', 'Weak label mixing plastics, driftwood, and algae; never forced into plastic_like_floating_material.'),
    LabelMappingRule('floating_objects', 'Water', 'water_background', 'high', 'Water background.'),
    LabelMappingRule('floating_objects', 'Land', 'unmapped', 'excluded', 'Land mask.'),
    # Plastic Litter Project
    LabelMappingRule('plastic_litter_project', 'HDPE Target', 'plastic_like_floating_material', 'high', 'Controlled known HDPE polymer target (Sentinel-2 track only).'),
    LabelMappingRule('plastic_litter_project', 'PET Target', 'plastic_like_floating_material', 'high', 'Controlled known PET polymer target (Sentinel-2 track only).'),
    LabelMappingRule('plastic_litter_project', 'LDPE Target', 'plastic_like_floating_material', 'high', 'Controlled known LDPE polymer target (Sentinel-2 track only).'),
    LabelMappingRule('plastic_litter_project', 'Fishing Net', 'plastic_like_floating_material', 'medium', 'Synthetic fishing net target.'),
    LabelMappingRule('plastic_litter_project', 'Wood', 'floating_vegetation', 'high', 'Controlled wooden floating target.'),
    LabelMappingRule('plastic_litter_project', 'Kelp/Algae', 'seaweed_sargassum', 'high', 'Controlled macroalgae target.'),
    LabelMappingRule('plastic_litter_project', 'Marine Water', 'water_background', 'high', 'Marine background.'),
)

_MAPPING_LOOKUP: dict[tuple[str, str], LabelMappingRule] = {
    (rule.source_dataset.lower(), rule.source_class.lower()): rule
    for rule in LABEL_MAPPING_TABLE
}


def map_source_label(source_dataset: str, source_class: str) -> dict[str, str]:
    key = (source_dataset.strip().lower(), source_class.strip().lower())
    rule = _MAPPING_LOOKUP.get(key)
    if rule is None:
        return {
            'source_dataset': source_dataset,
            'source_class': source_class,
            'reefguard_class': 'uncertain_unknown',
            'mapping_confidence': 'low',
            'notes': 'No explicit mapping rule found; preserved as uncertain_unknown without silent discard.',
        }
    return {
        'source_dataset': rule.source_dataset,
        'source_class': rule.source_class,
        'reefguard_class': rule.reefguard_class,
        'mapping_confidence': rule.mapping_confidence,
        'notes': rule.notes,
    }


def normalize_geojson_annotations(
    geojson: dict[str, Any],
    *,
    source_dataset: str,
    label_property: str = 'class',
) -> dict[str, Any]:
    features = geojson.get('features') or []
    normalized_features: list[dict[str, Any]] = []
    for idx, feat in enumerate(features):
        props = dict(feat.get('properties') or {})
        raw_label = str(props.get(label_property) or props.get('label') or 'unknown')
        mapped = map_source_label(source_dataset, raw_label)
        geom = feat.get('geometry')
        geom_valid = False
        if isinstance(geom, dict):
            try:
                shp = shape(geom)
                geom_valid = not shp.is_empty and shp.is_valid
            except Exception:
                geom_valid = False
        normalized_features.append(
            {
                'type': 'Feature',
                'id': feat.get('id', f'{source_dataset}_{idx}'),
                'geometry': geom,
                'properties': {
                    **props,
                    'original_label': raw_label,
                    'reefguard_class': mapped['reefguard_class'],
                    'mapping_confidence': mapped['mapping_confidence'],
                    'mapping_notes': mapped['notes'],
                    'geometry_valid': geom_valid,
                },
            }
        )
    return {
        'type': 'FeatureCollection',
        'source_dataset': source_dataset,
        'features': normalized_features,
    }


def normalize_coco_annotations(
    coco_payload: dict[str, Any],
    *,
    source_dataset: str,
) -> dict[str, Any]:
    cat_by_id = {
        c['id']: str(c.get('name') or 'unknown')
        for c in (coco_payload.get('categories') or [])
        if isinstance(c, dict) and 'id' in c
    }
    normalized_anns: list[dict[str, Any]] = []
    for ann in coco_payload.get('annotations') or []:
        if not isinstance(ann, dict):
            continue
        raw_label = cat_by_id.get(ann.get('category_id'), 'unknown')
        mapped = map_source_label(source_dataset, raw_label)
        normalized_anns.append(
            {
                **ann,
                'original_label': raw_label,
                'reefguard_class': mapped['reefguard_class'],
                'mapping_confidence': mapped['mapping_confidence'],
                'mapping_notes': mapped['notes'],
            }
        )
    return {
        'images': list(coco_payload.get('images') or []),
        'categories': [
            {'id': idx, 'name': cls_name}
            for idx, cls_name in enumerate(REEFGUARD_CLASSES)
        ],
        'annotations': normalized_anns,
    }


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


def split_samples_by_scene(
    samples: list[dict[str, Any]],
    *,
    train_ratio: float = 0.70,
    val_ratio: float = 0.15,
    seed: int = 42,
) -> dict[str, Any]:
    """Leakage-resistant scene/region-level train/val/test split."""
    if not (0.0 < train_ratio < 1.0 and 0.0 <= val_ratio < 1.0 and train_ratio + val_ratio < 1.0):
        raise ValueError('Split ratios must leave a positive test fraction.')

    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    regions_by_group: dict[str, str] = {}
    for s in samples:
        scene_key = str(s.get('scene_id') or s.get('sample_id') or 'unknown_scene')
        region_key = str(s.get('geographic_region') or 'unknown_region')
        groups[scene_key].append(s)
        regions_by_group[scene_key] = region_key

    group_keys = sorted(groups.keys())
    rng = random.Random(seed)
    rng.shuffle(group_keys)

    n_groups = len(group_keys)
    if n_groups < 3:
        # Preserve scene grouping even on tiny sample sets; never split one scene across splits.
        assignments: dict[str, str] = {}
        split_order = ('train', 'val', 'test')
        for idx, gk in enumerate(group_keys):
            assignments[gk] = split_order[min(idx, 2)]
    else:
        n_train = max(1, int(round(n_groups * train_ratio)))
        n_val = max(1, int(round(n_groups * val_ratio)))
        if n_train + n_val >= n_groups:
            n_train = max(1, n_groups - 2)
            n_val = 1
        assignments = {}
        for idx, gk in enumerate(group_keys):
            if idx < n_train:
                assignments[gk] = 'train'
            elif idx < n_train + n_val:
                assignments[gk] = 'val'
            else:
                assignments[gk] = 'test'

    split_buckets: dict[str, list[dict[str, Any]]] = {'train': [], 'val': [], 'test': []}
    split_regions: dict[str, set[str]] = {'train': set(), 'val': set(), 'test': set()}
    for gk, bucket_name in assignments.items():
        split_buckets[bucket_name].extend(groups[gk])
        split_regions[bucket_name].add(regions_by_group[gk])

    train_val_regions = split_regions['train'] | split_regions['val']
    independent_geo_test = (
        len(split_regions['test']) > 0
        and len(split_regions['test'].intersection(train_val_regions)) == 0
    )

    return {
        'methodology': 'scene_level_grouped_split_no_spatial_patch_leakage',
        'random_seed': seed,
        'independent_geographic_test_achieved': independent_geo_test,
        'group_assignments': assignments,
        'splits': split_buckets,
        'counts': {k: len(v) for k, v in split_buckets.items()},
    }


def validate_and_prepare_samples(
    samples: list[dict[str, Any]],
    *,
    seed: int = 42,
) -> dict[str, Any]:
    """Validate raster/annotation pairs, detect duplicates, split by scene, and build quality report."""
    valid_samples: list[dict[str, Any]] = []
    invalid_samples: list[dict[str, Any]] = []
    seen_img_hashes: dict[str, str] = {}
    seen_ann_hashes: dict[str, str] = {}
    duplicate_images = 0
    duplicate_annotations = 0

    class_counts: Counter[str] = Counter()
    geo_counts: Counter[str] = Counter()
    sensor_counts: Counter[str] = Counter()
    res_counts: Counter[str] = Counter()
    missing_band_counts: Counter[str] = Counter()
    scene_ids: set[str] = set()

    for sample in samples:
        sid = str(sample.get('sample_id') or '')
        scene_id = str(sample.get('scene_id') or sid)
        scene_ids.add(scene_id)
        img_path = Path(str(sample.get('image_path') or ''))
        mask_path_raw = sample.get('mask_path')
        expected_bands = list(sample.get('expected_bands') or [])
        present_bands = list(sample.get('present_bands') or [])
        source_dataset = str(sample.get('source_dataset') or 'unknown')
        raw_label = str(sample.get('source_class') or 'unknown')
        mapped = map_source_label(source_dataset, raw_label)
        sensor = str(sample.get('sensor') or 'Sentinel-2 MSI')
        region = str(sample.get('geographic_region') or 'unknown')

        errors: list[str] = []
        if not img_path.exists() or not img_path.is_file():
            errors.append(f'Missing image file: {img_path}')
        else:
            img_hash = _sha256_file(img_path)
            if img_hash in seen_img_hashes:
                duplicate_images += 1
                errors.append(f'Duplicate image content of {seen_img_hashes[img_hash]}')
            else:
                seen_img_hashes[img_hash] = sid

            try:
                with rasterio.open(img_path) as src:
                    if src.crs is None:
                        errors.append('Image missing CRS.')
                    if src.width <= 0 or src.height <= 0 or src.count <= 0:
                        errors.append('Image has invalid dimensions or band count.')
                    res_x = round(abs(float(src.transform.a)), 3)
                    res_counts[f'{res_x}m'] += 1

                    if mask_path_raw:
                        mpath = Path(str(mask_path_raw))
                        if not mpath.exists():
                            errors.append(f'Missing mask file: {mpath}')
                        else:
                            ann_hash = _sha256_file(mpath)
                            if ann_hash in seen_ann_hashes:
                                duplicate_annotations += 1
                            else:
                                seen_ann_hashes[ann_hash] = sid
                            with rasterio.open(mpath) as msrc:
                                if msrc.crs != src.crs:
                                    errors.append('Image/mask CRS mismatch.')
                                if (msrc.width, msrc.height) != (src.width, src.height):
                                    errors.append('Image/mask dimension mismatch.')
                                if msrc.transform != src.transform:
                                    errors.append('Image/mask affine transform mismatch.')
            except Exception as exc:
                errors.append(f'Rasterio open/validation error: {exc}')

        for b in expected_bands:
            if b not in present_bands:
                missing_band_counts[b] += 1

        sensor_counts[sensor] += 1
        geo_counts[region] += 1

        if errors:
            invalid_samples.append({**sample, 'validation_errors': errors})
        else:
            class_counts[mapped['reefguard_class']] += 1
            valid_samples.append({**sample, 'mapped_label': mapped})

    split_result = split_samples_by_scene(valid_samples, seed=seed)

    total_valid = len(valid_samples)
    imbalance_warning = None
    if class_counts:
        max_c = max(class_counts.values())
        min_c = min(class_counts.values())
        if min_c > 0 and (max_c / min_c) >= 5.0:
            imbalance_warning = (
                f'Severe class imbalance detected (max/min ratio {(max_c / min_c):.1f}x).'
            )

    report = {
        'generated_at_utc': datetime.now(timezone.utc).isoformat(),
        'scene_count': len(scene_ids),
        'image_count': len(samples),
        'valid_sample_count': total_valid,
        'invalid_sample_count': len(invalid_samples),
        'class_distribution': dict(class_counts),
        'geographic_distribution': dict(geo_counts),
        'sensor_distribution': dict(sensor_counts),
        'resolution_distribution': dict(res_counts),
        'missing_band_statistics': dict(missing_band_counts),
        'duplicate_image_count': duplicate_images,
        'duplicate_annotation_count': duplicate_annotations,
        'split_methodology': split_result['methodology'],
        'random_seed': seed,
        'independent_geographic_test_achieved': split_result['independent_geographic_test_achieved'],
        'train_val_test_distribution': split_result['counts'],
        'class_imbalance_warning': imbalance_warning,
        'known_biases': [
            'Potential atmospheric correction shift between ACOLITE benchmarks (MARIDA) and Sen2Cor L2A.',
            'Sub-pixel mixing for targets smaller than 10 m Sentinel-2 resolution.',
            'Regional geographic bias if test scenes overlap training coastal basins.',
        ],
    }

    return {
        'report': report,
        'valid_samples': valid_samples,
        'invalid_samples': invalid_samples,
        'splits': split_result['splits'],
    }


def render_quality_report_markdown(report: dict[str, Any]) -> str:
    lines = [
        '# REEFGUARD Dataset Quality Report',
        '',
        f"- **Generated (UTC):** `{report['generated_at_utc']}`",
        f"- **Scenes:** `{report['scene_count']}`",
        f"- **Images:** `{report['image_count']}`",
        f"- **Valid Samples:** `{report['valid_sample_count']}`",
        f"- **Invalid Samples:** `{report['invalid_sample_count']}`",
        f"- **Duplicate Images:** `{report['duplicate_image_count']}`",
        f"- **Duplicate Annotations:** `{report['duplicate_annotation_count']}`",
        f"- **Split Methodology:** `{report['split_methodology']}` (seed `{report['random_seed']}`)",
        f"- **Independent Geographic Test Achieved:** `{report['independent_geographic_test_achieved']}`",
        f"- **Train / Val / Test Counts:** `{report['train_val_test_distribution']}`",
        '',
        '## Distributions',
        f"- **Classes:** `{report['class_distribution']}`",
        f"- **Regions:** `{report['geographic_distribution']}`",
        f"- **Sensors:** `{report['sensor_distribution']}`",
        f"- **Resolutions:** `{report['resolution_distribution']}`",
        f"- **Missing Bands:** `{report['missing_band_statistics']}`",
    ]
    if report.get('class_imbalance_warning'):
        lines.extend(['', f"> **Class Imbalance:** {report['class_imbalance_warning']}"])
    lines.extend(['', '## Known Dataset Biases'])
    for b in report.get('known_biases', []):
        lines.append(f'- {b}')
    return '\n'.join(lines) + '\n'


class DatasetRegistryService:
    def __init__(self, registry_path: Path | None = None) -> None:
        self._registry_path = registry_path or DEFAULT_REGISTRY_PATH

    def _load(self) -> dict[str, Any]:
        if not self._registry_path.exists():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f'Dataset registry not found at {self._registry_path}',
            )
        return json.loads(self._registry_path.read_text(encoding='utf-8'))

    def list_datasets(self) -> dict[str, Any]:
        data = self._load()
        return {
            'version': data.get('version', '1.0.0'),
            'notes': data.get('notes', ''),
            'datasets': list(data.get('datasets') or []),
            'label_mapping_rules': [
                {
                    'source_dataset': r.source_dataset,
                    'source_class': r.source_class,
                    'reefguard_class': r.reefguard_class,
                    'mapping_confidence': r.mapping_confidence,
                    'notes': r.notes,
                }
                for r in LABEL_MAPPING_TABLE
            ],
        }

    def get_dataset(self, dataset_id: str) -> dict[str, Any]:
        data = self._load()
        for ds in data.get('datasets') or []:
            if ds.get('dataset_id') == dataset_id:
                return ds
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Dataset '{dataset_id}' not found in registry.",
        )


dataset_registry_service = DatasetRegistryService()
