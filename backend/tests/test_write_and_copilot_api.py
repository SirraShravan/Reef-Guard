"""Integration tests for Hotspot PATCH, Drift Simulation POST, and Copilot POST APIs."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.database import SessionLocal, verify_postgis_extension
from app.main import app
from app.models.drift import DriftRun
from app.models.hotspot import CoastalHotspot, HotspotStatusHistory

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


@requires_live_db
def test_hotspot_status_update_and_history_audit() -> None:
    # 1. Update status via PATCH
    res = client.patch(
        '/api/hotspots/HS-BOB-01/status',
        json={
            'verification_status': 'Field Team Dispatched',
            'changed_by': 'pytest_operator',
            'reason': 'Automated verification test',
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body['sector_code'] == 'HS-BOB-01'
    assert body['verification_status'] == 'Field Team Dispatched'

    # 2. Verify hotspot_status_history row created
    with SessionLocal() as session:
        hs = session.scalar(
            select(CoastalHotspot).where(CoastalHotspot.sector_code == 'HS-BOB-01')
        )
        assert hs is not None
        hist = session.scalars(
            select(HotspotStatusHistory)
            .where(HotspotStatusHistory.hotspot_id == hs.id)
            .order_by(HotspotStatusHistory.changed_at_utc.desc())
        ).all()
        assert len(hist) >= 1
        assert hist[0].new_status == 'Field Team Dispatched'
        assert hist[0].changed_by == 'pytest_operator'

    # Restore original status
    restore = client.patch(
        '/api/hotspots/HS-BOB-01/status',
        json={'verification_status': 'Pending Verification', 'changed_by': 'pytest_cleanup'},
    )
    assert restore.status_code == 200


@requires_live_db
def test_hotspot_status_invalid_id_and_invalid_value() -> None:
    not_found = client.patch(
        '/api/hotspots/HS-INVALID-999/status',
        json={'verification_status': 'Verified Plastic'},
    )
    assert not_found.status_code == 404

    invalid_val = client.patch(
        '/api/hotspots/HS-BOB-01/status',
        json={'verification_status': 'Confirmed Polymer Magic'},
    )
    assert invalid_val.status_code == 422


@requires_live_db
def test_create_drift_run_pending_and_invalid_detection() -> None:
    res = client.post(
        '/api/drift-runs',
        json={
            'detection_id': 'DET-2026-0842',
            'duration_hours': 72,
            'particle_count': 1500,
            'windage_percent': 2.0,
            'stokes_drift_enabled': True,
        },
    )
    assert res.status_code == 201
    body = res.json()
    assert body['status'] == 'queued'
    assert body['completed_at_utc'] is None
    assert body['windage_factor'] == pytest.approx(0.02)
    assert body['results_metadata']['is_simulated'] is True
    assert body['results_metadata']['simulation_executed'] is False

    # Clean up created test run so seed state remains clean
    with SessionLocal() as session:
        run = session.scalar(select(DriftRun).where(DriftRun.run_code == body['run_code']))
        if run is not None:
            session.delete(run)
            session.commit()

    missing_det = client.post(
        '/api/drift-runs',
        json={'detection_id': 'DET-MISSING-000'},
    )
    assert missing_det.status_code == 404

    invalid_windage = client.post(
        '/api/drift-runs',
        json={'detection_id': 'DET-2026-0842', 'windage_percent': 45.0},
    )
    assert invalid_windage.status_code == 422


@requires_live_db
def test_copilot_database_grounded_queries_and_empty_basin() -> None:
    res = client.post(
        '/api/copilot/query',
        json={
            'query': 'Summarize detections, coastal hotspots, currents, and drift runs.',
            'basin_id': 'bay_of_bengal',
            'forecast_hour': 48,
            'selected_detection_id': 'DET-2026-0842',
        },
    )
    assert res.status_code == 200
    msg = res.json()['message']
    assert 'DET-2026-0842' in msg['content']
    assert 'HS-BOB-01' in msg['content']
    assert 'synthetic' in msg['content'].lower()
    assert 'is_simulated=True' in msg['content']
    assert len(msg['mcpCalls']) >= 4

    empty_res = client.post(
        '/api/copilot/query',
        json={'query': 'Any detections?', 'basin_id': 'nonexistent_basin'},
    )
    assert empty_res.status_code == 200
    assert 'No marine basin record found' in empty_res.json()['message']['content']
