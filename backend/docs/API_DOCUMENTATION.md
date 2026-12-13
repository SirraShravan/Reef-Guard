# REEFGUARD / COASTWISE FastAPI REST API Documentation

Base URL: `http://localhost:8000/api`  
Interactive Swagger UI: `http://localhost:8000/docs`  
ReDoc UI: `http://localhost:8000/redoc`

---

## Endpoints Overview

| Method | Path | Description |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Verify API, PostgreSQL connection, and PostGIS version. |
| `GET` | `/api/dashboard/summary` | Aggregate counts with explicit synthetic vs. real provenance. |
| `GET` | `/api/basins` | List marine AOI basins with `MultiPolygon` GeoJSON boundaries. |
| `GET` | `/api/basins/{basin_id}` | Retrieve a single basin by ID (`404` if missing). |
| `GET` | `/api/detections` | Filterable, paginated candidate debris detections with PostGIS spatial queries. |
| `GET` | `/api/detections/{detection_id}` | Detection detail by UUID or `external_code` including spectral measurements. |
| `GET` | `/api/hotspots` | Paginated coastal accumulation risk sectors with PostGIS `bbox` filter. |
| `GET` | `/api/environment` | Met-ocean forcing observations with explicit provider & physical units. |
| `GET` | `/api/drift-runs` | Paginated OpenDrift Lagrangian simulation runs. |
| `GET` | `/api/drift-runs/{run_id}` | Drift run detail by UUID or `run_code` including simulated particle trajectories. |

---

## Query Parameters & Example Requests

### `GET /api/detections`
- `basin_id`: e.g. `bay_of_bengal`
- `min_confidence`: float `0.0` – `1.0`
- `detection_class`: `plastic | seaweed | foam | wave_glint`
- `date_from`, `date_to`: ISO 8601 UTC timestamps
- `bbox`: `min_lon,min_lat,max_lon,max_lat` (SRID 4326)
- `near_lat`, `near_lon`, `radius_km`: PostGIS `ST_DWithin` radial search
- `limit` (`1..200`, default `50`), `offset` (`>= 0`, default `0`)

```bash
curl "http://localhost:8000/api/detections?basin_id=bay_of_bengal&min_confidence=0.80&limit=10&offset=0"
```

### `GET /api/hotspots`
- `basin_id`, `risk_category` (`P1 | P2 | P3`), `verification_status`, `bbox`, `limit`, `offset`

```bash
curl "http://localhost:8000/api/hotspots?basin_id=bay_of_bengal&risk_category=P1"
```

### `GET /api/environment`
- `basin_id`, `source_provider` (`Copernicus Marine | INCOIS | ERA5`), `date_from`, `date_to`, `limit`, `offset`

```bash
curl "http://localhost:8000/api/environment?basin_id=bay_of_bengal"
```

### `GET /api/drift-runs` & `GET /api/drift-runs/{run_id}`
- `basin_id`, `detection_id` (UUID), `status` (`queued | running | completed | failed`), `limit`, `offset`

```bash
curl "http://localhost:8000/api/drift-runs/OD-BOB-01-DEMO"
```

---

## Provenance Conventions

- `is_synthetic: true` identifies seeded demonstration records.
- `is_simulated: true` on `drift_trajectories` distinguishes modeled OpenDrift particle positions from observed satellite detections.
- Satellite detections represent **candidate floating marine debris aggregations**, not individual plastic objects or confirmed polymer identification.
