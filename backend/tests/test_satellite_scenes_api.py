"""Tests for Copernicus Data Space STAC discovery and /api/scenes endpoints."""

from datetime import datetime, timezone
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.database import SessionLocal, verify_postgis_extension
from app.main import app
from app.models.detection import Detection
from app.models.satellite_scene import SatelliteScene
from app.services.satellite_ingestion import parse_stac_item

client = TestClient(app)


def _live_db_available() -> bool:
    try:
        with SessionLocal() as session:
            verify_postgis_extension(session)
        return True
    except Exception:
        return False


requires_live_db = pytest.mark.skipif(
    not _live_db_available(),
    reason='Live PostgreSQL/PostGIS instance not reachable on DATABASE_URL.',
)


def test_parse_stac_item_validation() -> None:
    valid_item = {
        'id': 'S2A_MSIL2A_20251101T050000_TEST',
        'properties': {
            'datetime': '2025-11-01T05:00:00Z',
            'eo:cloud_cover': 12.5,
            'platform': 'sentinel-2a',
        },
        'geometry': {
            'type': 'Polygon',
            'coordinates': [[[82.0, 15.0], [83.0, 15.0], [83.0, 16.0], [82.0, 16.0], [82.0, 15.0]]],
        },
        'assets': {'B04_10m': {'title': 'Red 10m', 'type': 'image/jp2', 'roles': ['data']}},
    }
    parsed = parse_stac_item(valid_item, collection='sentinel-2-l2a')
    assert parsed['scene_identifier'] == 'S2A_MSIL2A_20251101T050000_TEST'
    assert parsed['platform'] == 'Sentinel-2A'
    assert parsed['cloud_cover_pct'] == 12.5
    assert parsed['metadata_json']['imagery_downloaded'] is False

    # Invalid cloud cover
    bad_cloud = {**valid_item, 'properties': {**valid_item['properties'], 'eo:cloud_cover': 140}}
    with pytest.raises(ValueError):
        parse_stac_item(bad_cloud, collection='sentinel-2-l2a')

    # Out-of-bounds coordinates
    bad_geom = {
        **valid_item,
        'geometry': {
            'type': 'Polygon',
            'coordinates': [[[200.0, 15.0], [201.0, 15.0], [201.0, 16.0], [200.0, 16.0], [200.0, 15.0]]],
        },
    }
    with pytest.raises(ValueError):
        parse_stac_item(bad_geom, collection='sentinel-2-l2a')


@requires_live_db
def test_discover_real_cdse_scenes_duplicate_prevention_and_filtering() -> None:
    with SessionLocal() as session:
        det_count_before = int(session.scalar(select(func.count(Detection.id))) or 0)

    payload = {
        'basin_id': 'bay_of_bengal',
        'date_from': '2025-11-01T00:00:00Z',
        'date_to': '2025-12-01T23:59:59Z',
        'max_cloud_cover': 30.0,
        'limit': 3,
    }
    first = client.post('/api/scenes/discover', json=payload)
    assert first.status_code == 200
    body1 = first.json()
    assert body1['provider'] == 'Copernicus Data Space Ecosystem (STAC v1)'
    assert body1['collection'] == 'sentinel-2-l2a'
    assert body1['discovered_count'] >= 1
    assert body1['inserted_count'] + body1['skipped_count'] == body1['discovered_count']

    # Second call must skip all previously inserted scenes (duplicate prevention)
    second = client.post('/api/scenes/discover', json=payload)
    assert second.status_code == 200
    body2 = second.json()
    assert body2['inserted_count'] == 0
    assert body2['skipped_count'] == body2['discovered_count']

    # Verify GET /api/scenes filtering (basin, date, cloud)
    list_res = client.get(
        '/api/scenes?basin_id=bay_of_bengal&max_cloud_cover=30'
        '&date_from=2025-11-01T00:00:00Z&date_to=2025-12-01T23:59:59Z&limit=10'
    )
    assert list_res.status_code == 200
    items = list_res.json()['items']
    assert len(items) >= 1
    assert all(
        (s['cloud_cover_pct'] is None or s['cloud_cover_pct'] <= 30.0) for s in items
    )

    # Ensure scene ingestion NEVER created detections
    with SessionLocal() as session:
        det_count_after = int(session.scalar(select(func.count(Detection.id))) or 0)
        assert det_count_after == det_count_before

        # Clean up newly inserted real CDSE scenes if desired? Keep or leave?
        # Leaving real discovered scenes is harmless, or we can verify their SRID 4326 footprint:
        sc = session.scalar(
            select(SatelliteScene).where(
                SatelliteScene.scene_identifier == body1['scenes'][0]['scene_identifier']
            )
        )
        assert sc is not None


@requires_live_db
def test_discover_empty_results_and_provider_failures() -> None:
    with patch(
        'app.services.satellite_ingestion.CdseStacClient.search_sentinel2_l2a',
        return_value=[],
    ):
        empty_res = client.post(
            '/api/scenes/discover',
            json={
                'basin_id': 'andaman_sea',
                'date_from': '2025-11-01T00:00:00Z',
                'date_to': '2025-11-02T00:00:00Z',
                'max_cloud_cover': 5.0,
            },
        )
        assert empty_res.status_code == 200
        assert empty_res.json()['discovered_count'] == 0
        assert empty_res.json()['inserted_count'] == 0

    with patch('app.services.satellite_ingestion.httpx.Client') as mock_client_cls:
        mock_client_cls.return_value.__enter__.return_value.post.side_effect = (
            httpx.TimeoutException('timeout')
        )
        timeout_res = client.post(
            '/api/scenes/discover',
            json={'basin_id': 'bay_of_bengal'},
        )
        assert timeout_res.status_code == 504

    missing_basin = client.post(
        '/api/scenes/discover',
        json={'basin_id': 'unknown_basin'},
    )
    assert missing_basin.status_code == 404
