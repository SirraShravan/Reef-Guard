"""Database-grounded assistant service for REEFGUARD / COASTWISE.

Architecture note:
This initial implementation queries PostgreSQL + PostGIS via the existing
repository layer and formats deterministic, provenance-tagged answers.
It does NOT invoke an external LLM or vector RAG pipeline yet, and explicitly
distinguishes synthetic demonstration data, real observations, and simulated
OpenDrift predictions.
"""

import time
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy.orm import Session

from app.repositories.basin_repo import BasinRepository
from app.repositories.detection_repo import DetectionRepository
from app.repositories.drift_repo import DriftRepository
from app.repositories.environment_repo import EnvironmentRepository
from app.repositories.hotspot_repo import HotspotRepository
from app.schemas.copilot import (
    CopilotAction,
    CopilotDbReference,
    CopilotMessageOut,
    CopilotQueryRequest,
    CopilotQueryResponse,
)

_basin_repo = BasinRepository()
_detection_repo = DetectionRepository()
_hotspot_repo = HotspotRepository()
_env_repo = EnvironmentRepository()
_drift_repo = DriftRepository()


class CopilotService:
    def query(self, db: Session, payload: CopilotQueryRequest) -> CopilotQueryResponse:
        t0 = time.perf_counter()
        q_lower = payload.query.lower()
        db_refs: list[CopilotDbReference] = []
        actions: list[CopilotAction] = []
        sections: list[str] = []

        basin = _basin_repo.get_by_id(db, payload.basin_id) if payload.basin_id else None
        basin_label = basin.name if basin else (payload.basin_id or 'all basins')
        if payload.basin_id and basin is None:
            return CopilotQueryResponse(
                message=CopilotMessageOut(
                    id=f'msg-{uuid4().hex[:8]}',
                    role='assistant',
                    timestamp=datetime.now(timezone.utc).strftime('%H:%M UTC'),
                    content=(
                        f"No marine basin record found for basin_id='{payload.basin_id}' in PostgreSQL. "
                        'Please select a valid basin (e.g. bay_of_bengal, arabian_sea, andaman_sea).'
                    ),
                    mcpCalls=[],
                    actions=[],
                )
            )

        # Focused detection if requested or relevant
        if payload.selected_detection_id:
            det = _detection_repo.get_by_id_or_code(db, payload.selected_detection_id)
            if det is not None:
                prov = 'synthetic demonstration record' if det.is_synthetic else 'satellite observation'
                spec_summary = (
                    f"FDI={det.spectral_measurements[0].fdi}, NDVI={det.spectral_measurements[0].ndvi}"
                    if det.spectral_measurements
                    else 'no spectral bands recorded'
                )
                sections.append(
                    f"Selected detection {det.external_code} ({det.name}) [{prov}]: "
                    f"class='{det.detection_class}', confidence={det.confidence_score:.2f}, "
                    f"area={det.estimated_area_m2:.0f} m², source={det.satellite_source}, {spec_summary}. "
                    'Note: satellite detections represent candidate floating debris aggregations, not confirmed polymer ID.'
                )
                actions.append(
                    CopilotAction(
                        label=f'Inspect {det.external_code}',
                        type='fly_to_detection',
                        targetId=det.external_code,
                    )
                )

        # Query detections
        detections, det_total = _detection_repo.list_filtered(
            db, basin_id=payload.basin_id, limit=5, offset=0
        )
        db_refs.append(
            CopilotDbReference(
                server='postgres-postgis',
                tool='detections.list_filtered',
                querySummary=f"basin_id={payload.basin_id or 'ALL'}",
                latencyMs=max(1, int((time.perf_counter() - t0) * 1000)),
                recordCount=det_total,
            )
        )

        # Query hotspots
        hotspots, hs_total = _hotspot_repo.list_filtered(
            db, basin_id=payload.basin_id, limit=5, offset=0
        )
        db_refs.append(
            CopilotDbReference(
                server='postgres-postgis',
                tool='coastal_hotspots.list_filtered',
                querySummary=f"basin_id={payload.basin_id or 'ALL'}",
                latencyMs=max(1, int((time.perf_counter() - t0) * 1000)),
                recordCount=hs_total,
            )
        )

        # Query environment
        env_obs, env_total = _env_repo.list_filtered(
            db, basin_id=payload.basin_id, limit=5, offset=0
        )
        db_refs.append(
            CopilotDbReference(
                server='postgres-postgis',
                tool='metocean_observations.list_filtered',
                querySummary=f"basin_id={payload.basin_id or 'ALL'}",
                latencyMs=max(1, int((time.perf_counter() - t0) * 1000)),
                recordCount=env_total,
            )
        )

        # Query drift runs
        drift_runs, drift_total = _drift_repo.list_filtered(
            db, basin_id=payload.basin_id, limit=5, offset=0
        )
        db_refs.append(
            CopilotDbReference(
                server='postgres-postgis',
                tool='drift_runs.list_filtered',
                querySummary=f"basin_id={payload.basin_id or 'ALL'}",
                latencyMs=max(1, int((time.perf_counter() - t0) * 1000)),
                recordCount=drift_total,
            )
        )

        if det_total == 0 and hs_total == 0 and env_total == 0 and drift_total == 0:
            return CopilotQueryResponse(
                message=CopilotMessageOut(
                    id=f'msg-{uuid4().hex[:8]}',
                    role='assistant',
                    timestamp=datetime.now(timezone.utc).strftime('%H:%M UTC'),
                    content=(
                        f'No detections, coastal hotspots, environmental observations, or drift runs '
                        f'are currently available in PostgreSQL for {basin_label}.'
                    ),
                    mcpCalls=db_refs,
                    actions=[],
                )
            )

        wants_hotspots = any(k in q_lower for k in ('hotspot', 'coastal', 'strand', 'beach', 'p1', 'cleanup', 'risk'))
        wants_env = any(k in q_lower for k in ('current', 'wind', 'wave', 'stokes', 'sst', 'metocean', 'environment'))
        wants_drift = any(k in q_lower for k in ('drift', 'opendrift', 'trajectory', 'simulation', 'forecast'))
        wants_det = any(k in q_lower for k in ('detect', 'plastic', 'seaweed', 'sargassum', 'fdi', 'debris')) or not (
            wants_hotspots or wants_env or wants_drift
        )

        if wants_det:
            if detections:
                syn_count = sum(1 for d in detections if d.is_synthetic)
                real_count = len(detections) - syn_count
                top_d = detections[0]
                sections.append(
                    f'Detections in {basin_label}: {det_total} total '
                    f'({syn_count} synthetic demo, {real_count} real in top {len(detections)}). '
                    f'Top record: {top_d.external_code} ({top_d.name}), class={top_d.detection_class}, '
                    f'confidence={top_d.confidence_score:.2f}, area={top_d.estimated_area_m2:.0f} m².'
                )
                if not payload.selected_detection_id:
                    actions.append(
                        CopilotAction(
                            label=f'Inspect {top_d.external_code}',
                            type='fly_to_detection',
                            targetId=top_d.external_code,
                        )
                    )
            else:
                sections.append(f'Detections in {basin_label}: no detection records available in PostgreSQL.')

        if wants_hotspots:
            if hotspots:
                top_h = hotspots[0]
                prov = 'synthetic demo' if top_h.is_synthetic else 'operational'
                sections.append(
                    f'Coastal hotspots in {basin_label}: {hs_total} sector(s). '
                    f'Highest priority [{prov}]: {top_h.sector_code} ({top_h.sector_name}, {top_h.risk_category}), '
                    f'modeled beaching probability={top_h.estimated_beaching_probability:.0%}, '
                    f'arrival window={top_h.expected_arrival_window}, status={top_h.verification_status}.'
                )
                actions.append(
                    CopilotAction(
                        label=f'Fly to {top_h.sector_code}',
                        type='fly_to_hotspot',
                        targetId=top_h.sector_code,
                    )
                )
            else:
                sections.append(f'Coastal hotspots in {basin_label}: no hotspot records available in PostgreSQL.')

        if wants_env:
            if env_obs:
                obs = env_obs[0]
                prov = 'synthetic demo' if obs.is_synthetic else 'measured/reanalysis'
                sections.append(
                    f'Met-ocean conditions in {basin_label} ({obs.source_provider}, {prov}): '
                    f'current={obs.current_speed_ms} {obs.current_speed_unit} @ {obs.current_direction_deg}°, '
                    f'wind={obs.wind_speed_ms} {obs.wind_speed_unit} @ {obs.wind_direction_deg}°, '
                    f'Hs={obs.wave_height_m} {obs.wave_height_unit}, '
                    f'Stokes={obs.stokes_drift_ms} {obs.stokes_drift_unit}.'
                )
            else:
                sections.append(f'Met-ocean conditions in {basin_label}: no environmental observations available in PostgreSQL.')

        if wants_drift:
            if drift_runs:
                r = drift_runs[0]
                sections.append(
                    f'OpenDrift simulations in {basin_label} (simulated, is_simulated=True): '
                    f'{drift_total} run(s). Latest: {r.run_code} ({r.opendrift_model}), '
                    f'status={r.status}, duration={r.duration_hours}h, particles={r.particle_count}, '
                    f'windage={r.windage_factor * 100:.1f}%.'
                )
                if r.status == 'completed':
                    actions.append(
                        CopilotAction(
                            label='View T+48h Drift',
                            type='set_forecast_hour',
                            forecastHour=48,
                        )
                    )
            else:
                sections.append(f'OpenDrift simulations in {basin_label}: no drift runs recorded in PostgreSQL.')

        sections.append(
            'Source: Database-grounded assistant (PostgreSQL/PostGIS). No external LLM or vector RAG pipeline is attached.'
        )

        return CopilotQueryResponse(
            message=CopilotMessageOut(
                id=f'msg-{uuid4().hex[:8]}',
                role='assistant',
                timestamp=datetime.now(timezone.utc).strftime('%H:%M UTC'),
                content=' '.join(sections),
                mcpCalls=db_refs,
                citations=[],
                actions=actions,
            )
        )


copilot_service = CopilotService()
