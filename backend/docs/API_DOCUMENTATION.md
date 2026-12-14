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
| `GET` | `/api/scenes` | List ingested Sentinel-2 scene metadata. |
| `POST` | `/api/scenes/discover` | Discover Sentinel-2 L2A scenes from CDSE STAC and store metadata. |
| `GET` | `/api/scenes/{scene_id}/assets` | Inspect STAC assets for B02, B03, B04, B06, B08, B11, SCL (and TCI). |
| `POST` | `/api/scenes/{scene_id}/assets/{asset_key}/download` | Download a native-GSD raster (B02/B03/B04 10 m; B06/B11/SCL 20 m). Rejects `B11_60m`. |
| `GET` | `/api/scenes/{scene_id}/assets/{asset_key}/inspect` | Inspect a downloaded raster (CRS, transform, GSD, statistics). |
| `POST` | `/api/scenes/{scene_id}/process-indices` | Compute NDVI, NDWI, and FDI on the 10 m grid. |
| `GET` | `/api/scenes/{scene_id}/indices` | Spectral index processing status. |
| `POST` | `/api/scenes/{scene_id}/process-cloud-mask` | Apply SCL nearest-neighbor cloud masking. |
| `GET` | `/api/scenes/{scene_id}/cloud-mask` | Cloud-mask status and quality statistics. |
| `POST` | `/api/scenes/{scene_id}/process-alignment` | Align native 20 m B06/B11 onto the B02 10 m grid (bilinear; originals unchanged). |
| `GET` | `/api/scenes/{scene_id}/alignment` | B06/B11 alignment status and GeoTIFF metadata. |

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

### Sentinel-2 scene processing

Catalog bands and expected native ground sample distance:

| Band | Native GSD |
| :--- | :--- |
| B02, B03, B04, B08 | 10 m |
| B06, B11, SCL | 20 m |

`POST /api/scenes/{scene_id}/process-alignment` writes `B06_aligned_10m.tif` and `B11_aligned_10m.tif` under `data/processed/{scene_identifier}/aligned/`. Upsampling does not increase effective spatial resolution; artifacts record `effective_native_resolution_m = 20`. SCL is never bilinearly interpolated.

```bash
curl -X POST "http://localhost:8000/api/scenes/{scene_id}/process-alignment"
```

---

## Provenance Conventions

- `is_synthetic: true` identifies seeded demonstration records.
- `is_simulated: true` on `drift_trajectories` distinguishes modeled OpenDrift particle positions from observed satellite detections.
- Satellite detections represent **candidate floating marine debris aggregations**, not individual plastic objects or confirmed polymer identification.
