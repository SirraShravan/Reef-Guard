"""FastAPI REST API integration tests using TestClient."""

import pytest
from fastapi.testclient import TestClient

from app.core.database import SessionLocal, verify_postgis_extension
from app.main import app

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


def test_openapi_swagger_routes_registered() -> None:
    response = client.get('/openapi.json')
    assert response.status_code == 200
    paths = response.json()['paths']
    expected_paths = {
        '/api/health',
        '/api/dashboard/summary',
        '/api/basins',
        '/api/basins/{basin_id}',
        '/api/detections',
        '/api/detections/{detection_id}',
        '/api/hotspots',
        '/api/environment',
        '/api/drift-runs',
        '/api/drift-runs/{run_id}',
    }
    assert expected_paths.issubset(set(paths.keys()))


@requires_live_db
def test_health_endpoint() -> None:
    response = client.get('/api/health')
    assert response.status_code == 200
    data = response.json()
    assert data['status'] == 'ok'
    assert data['database'] == 'connected'
    assert data['postgis_version']


@requires_live_db
def test_dashboard_summary_and_provenance() -> None:
    response = client.get('/api/dashboard/summary')
    assert response.status_code == 200
    data = response.json()
    assert data['total_basins'] >= 3
    assert data['total_detections'] >= 3
    assert data['synthetic_detections'] == data['total_detections']
    assert data['real_detections'] == 0
    assert 'is_synthetic=True' in data['provenance_notice']


@requires_live_db
def test_basins_list_and_detail_and_404() -> None:
    list_res = client.get('/api/basins')
    assert list_res.status_code == 200
    basins = list_res.json()
    assert len(basins) >= 3
    assert basins[0]['boundary_geojson']['type'] == 'MultiPolygon'

    detail_res = client.get('/api/basins/bay_of_bengal')
    assert detail_res.status_code == 200
    assert detail_res.json()['id'] == 'bay_of_bengal'

    missing_res = client.get('/api/basins/nonexistent_basin')
    assert missing_res.status_code == 404


@requires_live_db
def test_detections_filtering_pagination_and_404() -> None:
    res = client.get('/api/detections?basin_id=bay_of_bengal&min_confidence=0.8&limit=1&offset=0')
    assert res.status_code == 200
    body = res.json()
    assert body['pagination']['limit'] == 1
    assert body['pagination']['offset'] == 0
    assert len(body['items']) == 1
    item = body['items'][0]
    assert item['is_synthetic'] is True
    assert item['location_geojson']['type'] == 'Point'

    detail_res = client.get(f"/api/detections/{item['external_code']}")
    assert detail_res.status_code == 200
    assert len(detail_res.json()['spectral_measurements']) >= 1

    missing_res = client.get('/api/detections/DET-DOES-NOT-EXIST')
    assert missing_res.status_code == 404


@requires_live_db
def test_hotspots_environment_and_drift_runs() -> None:
    hs_res = client.get('/api/hotspots?basin_id=bay_of_bengal&limit=10')
    assert hs_res.status_code == 200
    hs_items = hs_res.json()['items']
    assert len(hs_items) >= 1
    assert hs_items[0]['is_synthetic'] is True

    env_res = client.get('/api/environment?basin_id=bay_of_bengal')
    assert env_res.status_code == 200
    env_items = env_res.json()['items']
    assert len(env_items) >= 1
    assert env_items[0]['current_speed_unit'] == 'm/s'

    drift_res = client.get('/api/drift-runs')
    assert drift_res.status_code == 200
    runs = drift_res.json()['items']
    assert len(runs) >= 1

    # Queued/pending runs may legitimately have zero trajectories
    queued_runs = [r for r in runs if r['status'] in ('queued', 'pending')]
    if queued_runs:
        queued_detail = client.get(f"/api/drift-runs/{queued_runs[0]['run_code']}")
        assert queued_detail.status_code == 200
        queued_trajs = queued_detail.json()['trajectories']
        assert isinstance(queued_trajs, list)
        assert len(queued_trajs) == 0
        assert all(t['is_simulated'] is True for t in queued_trajs)

    # Completed runs (e.g. seeded OD-BOB-01-DEMO) should have simulated trajectories
    completed_res = client.get('/api/drift-runs?status=completed')
    assert completed_res.status_code == 200
    completed_runs = completed_res.json()['items']
    assert len(completed_runs) >= 1

    target_completed = next(
        (r for r in completed_runs if r['run_code'] == 'OD-BOB-01-DEMO'),
        completed_runs[0],
    )
    run_detail = client.get(f"/api/drift-runs/{target_completed['run_code']}")
    assert run_detail.status_code == 200
    assert run_detail.json()['status'] == 'completed'
    trajs = run_detail.json()['trajectories']
    assert len(trajs) >= 1
    assert all(t['is_simulated'] is True for t in trajs)

    missing_run = client.get('/api/drift-runs/OD-INVALID-999')
    assert missing_run.status_code == 404
