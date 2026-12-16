from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import rasterio
from fastapi.testclient import TestClient
from rasterio.transform import from_origin

from app.main import app
from app.services.coastal_aoi import coastal_aoi_service, load_coastal_aois
from app.services.coastal_scene_discovery import (
    CoastalStacClient,
    build_coastal_stac_payload,
    evaluate_scene_suitability,
    parse_coastal_stac_item,
)
from app.services.dataset_preparation import (
    dataset_registry_service,
    map_source_label,
    normalize_coco_annotations,
    normalize_geojson_annotations,
    split_samples_by_scene,
    validate_and_prepare_samples,
)


def _write_synthetic_tif(path: Path, *, width: int = 16, height: int = 16, fill: int = 1, crs: str = 'EPSG:32644') -> None:
    arr = np.full((1, height, width), fill, dtype=np.uint16)
    with rasterio.open(
        path,
        'w',
        driver='GTiff',
        height=height,
        width=width,
        count=1,
        dtype='uint16',
        crs=crs,
        transform=from_origin(500000.0, 1900000.0, 10.0, 10.0),
    ) as dst:
        dst.write(arr)


def test_coastal_aoi_validation_and_marine_distinction() -> None:
    aois = load_coastal_aois()
    assert len(aois) >= 6
    ids = {a.aoi_id for a in aois}
    assert {
        'visakhapatnam_coast',
        'kakinada_coast',
        'krishna_godavari_delta',
        'chilika_odisha_coast',
        'chennai_coast',
        'pulicat_coast',
    }.issubset(ids)

    chilika = coastal_aoi_service.get_aoi('chilika_odisha_coast')
    assert chilika.polygon.intersects(chilika.offshore_polygon)
    assert len(chilika.estuarine_inland_zones) >= 1
    kakinada = coastal_aoi_service.get_aoi('kakinada_coast')
    assert any(o.get('aoi_id') == 'krishna_godavari_delta' for o in kakinada.overlapping_aois)


def test_stac_query_pagination_parsing_and_suitability_ranking(monkeypatch) -> None:
    aoi = coastal_aoi_service.get_aoi('kakinada_coast')
    dt_from = datetime(2026, 11, 1, tzinfo=timezone.utc)
    dt_to = datetime(2026, 12, 15, tzinfo=timezone.utc)
    payload = build_coastal_stac_payload(
        aoi=aoi,
        date_from=dt_from,
        date_to=dt_to,
        max_cloud_cover=25.0,
        limit=10,
        next_token='page2_tok',
    )
    assert payload['collections'] == ['sentinel-2-l2a']
    assert payload['intersects']['type'] == 'Polygon'
    assert payload['next'] == 'page2_tok'
    assert payload['query']['eo:cloud_cover']['lte'] == 25.0

    # Mock paginated STAC responses
    class _FakeResp:
        def __init__(self, data: dict) -> None:
            self._data = data

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return self._data

    calls = {'n': 0}

    class _FakeClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args) -> None:
            return None

        def post(self, url: str, json: dict) -> _FakeResp:
            calls['n'] += 1
            if calls['n'] == 1:
                return _FakeResp(
                    {
                        'features': [{'id': 'S2_PAGE1'}],
                        'links': [{'rel': 'next', 'body': {'next': 'tok2'}}],
                    }
                )
            return _FakeResp({'features': [{'id': 'S2_PAGE2'}], 'links': []})

    monkeypatch.setattr('app.services.coastal_scene_discovery.httpx.Client', _FakeClient)
    stac = CoastalStacClient()
    feats = stac.search_aoi_scenes(
        aoi=aoi,
        date_from=dt_from,
        date_to=dt_to,
        max_cloud_cover=25.0,
        limit=5,
        max_pages=2,
    )
    assert [f['id'] for f in feats] == ['S2_PAGE1', 'S2_PAGE2']

    sample_item = {
        'id': 'S2C_MSIL2A_20261210T050211_N0513_R119_T44QPD_20261210T075744',
        'properties': {
            'datetime': '2026-12-10T05:02:11Z',
            'eo:cloud_cover': 4.5,
            'platform': 'sentinel-2c',
            'grid:code': 'MGRS-44QPD',
            's2:processing_baseline': '05.13',
        },
        'geometry': aoi.geojson_geometry,
        'assets': {
            'B02_10m': {'href': 'https://dataspace.copernicus.eu/B02.jp2', 'type': 'image/jp2', 'gsd': 10},
            'B03_10m': {'href': 'https://dataspace.copernicus.eu/B03.jp2', 'type': 'image/jp2', 'gsd': 10},
            'B04_10m': {'href': 'https://dataspace.copernicus.eu/B04.jp2', 'type': 'image/jp2', 'gsd': 10},
            'B06_20m': {'href': 'https://dataspace.copernicus.eu/B06.jp2', 'type': 'image/jp2', 'gsd': 20},
            'B08_10m': {'href': 'https://dataspace.copernicus.eu/B08.jp2', 'type': 'image/jp2', 'gsd': 10},
            'B11_20m': {'href': 'https://dataspace.copernicus.eu/B11.jp2', 'type': 'image/jp2', 'gsd': 20},
            'SCL_20m': {'href': 'https://dataspace.copernicus.eu/SCL.jp2', 'type': 'image/jp2', 'gsd': 20},
        },
    }
    parsed = parse_coastal_stac_item(sample_item, collection='sentinel-2-l2a')
    meta = parsed['metadata_json']
    assert meta['processing_baseline'] == '05.13'
    assert meta['mgrs_tile'] == 'MGRS-44QPD'
    assert len(meta['available_bands']) == 7

    suit = evaluate_scene_suitability(
        aoi=aoi,
        footprint_geojson=aoi.geojson_geometry,
        cloud_cover_pct=4.5,
        acquired_at_utc=parsed['acquired_at_utc'],
        available_bands=meta['available_bands'],
        date_from=dt_from,
        date_to=dt_to,
    )
    assert suit['is_calibrated_suitability_score'] is False
    assert suit['is_engineering_heuristic'] is True
    assert suit['suitability_tier'] == 'recommended'
    assert suit['offshore_intersection_pct'] == 100.0


def test_dataset_registry_label_mapping_and_spatial_split(tmp_path: Path) -> None:
    reg = dataset_registry_service.list_datasets()
    ds_ids = {d['dataset_id'] for d in reg['datasets']}
    assert {'marida', 'mados', 'floating_objects', 'plastic_litter_project'}.issubset(ds_ids)

    # Weak label FloatingObjects must NOT be forced to plastic_like_floating_material
    weak_map = map_source_label('floating_objects', 'Floating Object')
    assert weak_map['reefguard_class'] == 'other_floating_material'
    unknown_map = map_source_label('marida', 'Unseen Class')
    assert unknown_map['reefguard_class'] == 'uncertain_unknown'

    gj = normalize_geojson_annotations(
        {
            'type': 'FeatureCollection',
            'features': [
                {
                    'type': 'Feature',
                    'geometry': {'type': 'Polygon', 'coordinates': [[[82.4, 16.9], [82.41, 16.9], [82.41, 16.91], [82.4, 16.91], [82.4, 16.9]]]},
                    'properties': {'class': 'Marine Debris'},
                }
            ],
        },
        source_dataset='marida',
    )
    assert gj['features'][0]['properties']['original_label'] == 'Marine Debris'
    assert gj['features'][0]['properties']['reefguard_class'] == 'plastic_like_floating_material'

    coco = normalize_coco_annotations(
        {
            'images': [{'id': 1, 'file_name': 'patch1.tif'}],
            'categories': [{'id': 10, 'name': 'Dense Sargassum'}],
            'annotations': [{'id': 100, 'image_id': 1, 'category_id': 10, 'bbox': [1, 1, 5, 5]}],
        },
        source_dataset='marida',
    )
    assert coco['annotations'][0]['reefguard_class'] == 'seaweed_sargassum'

    # Prepare synthetic samples across 3 distinct scenes/regions + 1 duplicate image
    samples = []
    for idx, (sc, reg_name, fill) in enumerate([
        ('SCENE_A', 'Kakinada', 1),
        ('SCENE_A', 'Kakinada', 2),
        ('SCENE_B', 'Visakhapatnam', 3),
        ('SCENE_C', 'Chennai', 4),
    ]):
        img_p = tmp_path / f'img_{idx}.tif'
        msk_p = tmp_path / f'msk_{idx}.tif'
        _write_synthetic_tif(img_p, fill=fill)
        _write_synthetic_tif(msk_p, fill=1)
        samples.append(
            {
                'sample_id': f's_{idx}',
                'scene_id': sc,
                'image_path': str(img_p),
                'mask_path': str(msk_p),
                'source_dataset': 'marida',
                'source_class': 'Marine Debris',
                'sensor': 'Sentinel-2 MSI',
                'geographic_region': reg_name,
                'expected_bands': ['B02', 'B08'],
                'present_bands': ['B02', 'B08'],
            }
        )
    # Add duplicate image of img_0
    dup_p = tmp_path / 'img_dup.tif'
    _write_synthetic_tif(dup_p, fill=1)
    samples.append(
        {
            'sample_id': 's_dup',
            'scene_id': 'SCENE_D',
            'image_path': str(dup_p),
            'source_dataset': 'marida',
            'source_class': 'Foam',
            'sensor': 'Sentinel-2 MSI',
            'geographic_region': 'Odisha',
            'expected_bands': ['B02', 'B08'],
            'present_bands': ['B02'],
        }
    )

    prep = validate_and_prepare_samples(samples, seed=42)
    rep = prep['report']
    assert rep['valid_sample_count'] == 4
    assert rep['invalid_sample_count'] == 1
    assert rep['duplicate_image_count'] == 1
    assert rep['missing_band_statistics']['B08'] == 1
    assert rep['independent_geographic_test_achieved'] is True

    # Ensure SCENE_A patches stayed in the exact same split (no spatial leakage)
    split_for_scene_a = {
        sp
        for sp, items in prep['splits'].items()
        for it in items
        if it['scene_id'] == 'SCENE_A'
    }
    assert len(split_for_scene_a) == 1

    # Direct split_samples_by_scene check
    sp_res = split_samples_by_scene(prep['valid_samples'], seed=7)
    assert sp_res['methodology'] == 'scene_level_grouped_split_no_spatial_patch_leakage'


def test_milestone_36_api_endpoints(tmp_path: Path) -> None:
    client = TestClient(app)

    aois_resp = client.get('/api/coastal-aois')
    assert aois_resp.status_code == 200
    assert aois_resp.json()['count'] >= 6

    ds_resp = client.get('/api/datasets')
    assert ds_resp.status_code == 200
    assert len(ds_resp.json()['datasets']) == 4

    ds_one = client.get('/api/datasets/marida')
    assert ds_one.status_code == 200
    assert ds_one.json()['dataset_id'] == 'marida'

    ds_missing = client.get('/api/datasets/unknown_ds')
    assert ds_missing.status_code == 404

    img_p = tmp_path / 'api_img.tif'
    _write_synthetic_tif(img_p, fill=5)
    val_resp = client.post(
        '/api/datasets/validate',
        json={
            'seed': 42,
            'samples': [
                {
                    'sample_id': 'api_1',
                    'scene_id': 'API_SCENE_1',
                    'image_path': str(img_p),
                    'source_dataset': 'marida',
                    'source_class': 'Marine Debris',
                    'sensor': 'Sentinel-2 MSI',
                    'geographic_region': 'Kakinada',
                }
            ],
        },
    )
    assert val_resp.status_code == 200
    assert val_resp.json()['report']['valid_sample_count'] == 1
    assert 'REEFGUARD Dataset Quality Report' in val_resp.json()['markdown_report']
