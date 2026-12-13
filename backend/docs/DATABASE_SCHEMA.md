# COASTWISE / REEFGUARD PostgreSQL + PostGIS Database Schema

## 1. Architecture & Entity Relationship Overview

The database is designed around **spatial-temporal traceability** using **PostgreSQL**, **PostGIS (SRID 4326 / WGS84)**, **SQLAlchemy 2.0**, and **Alembic**, with optional **pgvector** readiness for RAG.

```text
basins ──< detections ──< spectral_measurements
  │          │   └──< detection_sources >── satellite_scenes
  │          └──< drift_runs ──< drift_trajectories
  ├──< metocean_observations
  └──< coastal_hotspots ──< hotspot_status_history

model_versions ──< detections
knowledge_documents ──< document_chunks
```

---

## 2. Table & Column Descriptions

| Table | Primary Key | Key Columns & Purpose |
| :--- | :--- | :--- |
| `basins` | `id` (`String(64)`) | Marine AOI basins (`bay_of_bengal`, `arabian_sea`, `andaman_sea`), `boundary_geom` (`MultiPolygon`, 4326), center/zoom, active pass metadata. |
| `satellite_scenes` | `id` (`UUID`) | `scene_identifier` (unique), `sensor` (`Sentinel-2 MSI` / `Sentinel-1 SAR`), `acquired_at_utc`, `cloud_cover_pct`, `footprint_geom` (`Polygon`, 4326). |
| `model_versions` | `id` (`UUID`) | ML model registry (`version_tag` unique, `architecture`, `task_type`, `metrics_json`, `is_active`). |
| `detections` | `id` (`UUID`) | Candidate floating debris aggregations (`external_code` unique, `basin_id`, `model_version_id`, `location_geom` `Point`, `boundary_geom` `Polygon`, `detection_class`, `confidence_score`, `estimated_area_m2`, `is_synthetic`, `provenance_json`). |
| `detection_sources` | `id` (`UUID`) | Join table linking `detections` to contributing `satellite_scenes` (`sensor_role`, `contribution_weight`, unique `(detection_id, scene_id)`). |
| `spectral_measurements` | `id` (`UUID`) | Per-band optical/SAR values (`band_name`, `wavelength_nm`, `observed_value`, `unit`, `fdi`, `ndvi`, `ndwi`, unique `(detection_id, band_name)`). |
| `metocean_observations` | `id` (`UUID`) | Copernicus Marine / ERA5 / INCOIS forcing (`location_geom` `Point`, `current_speed_ms`, `wind_speed_ms`, `wave_height_m`, `stokes_drift_ms`, explicit `*_unit` columns, `source_provider`, `quality_flag`). |
| `drift_runs` | `id` (`UUID`) | OpenDrift `PlastDrift` simulation metadata (`run_code` unique, `detection_id`, `windage_factor`, `stokes_drift_enabled`, `duration_hours`, `particle_count`, `status`, `trajectory_geom` `LineString`). |
| `drift_trajectories` | `id` (`UUID`) | Simulated particle positions (`drift_run_id`, `particle_id`, `forecast_hour`, `timestamp_utc`, `position_geom` `Point`, `particle_status`, `is_simulated=True`). |
| `coastal_hotspots` | `id` (`UUID`) | Prioritized coastal accumulation risk sectors (`sector_code` unique, `location_geom` `Point`, `segment_geom` `LineString`, `estimated_beaching_probability`, `risk_category`, `priority_score`, `verification_status`). |
| `hotspot_status_history` | `id` (`UUID`) | Immutable audit trail of `coastal_hotspots.verification_status` transitions (`previous_status`, `new_status`, `changed_by`, `changed_at_utc`). |
| `knowledge_documents` | `id` (`UUID`) | Scientific papers, bulletins, and manuals (`title`, `source_url`, `publisher`, `publication_date`, `document_type`). |
| `document_chunks` | `id` (`UUID`) | Chunked text (`content`, `chunk_index`, `embedding` as `Vector(1536)` when `ENABLE_PGVECTOR=true` or `JSON` fallback). |

---

## 3. Spatial Types, Coordinate Order & Indexing Strategy

- **SRID 4326 (WGS84):** All `Geometry` columns store `(longitude, latitude)` in `[lon, lat]` order, matching GeoJSON (`RFC 7946`) and MapLibre GL JS expectations.
- **GiST Spatial Indexes:** Every `Geometry` column uses `spatial_index=True`, generating PostgreSQL `GiST` indexes (`idx_<table>_<column>`) for fast `ST_Intersects`, `ST_DWithin`, and bounding-box (`&&`) queries.
- **Composite B-Tree Indexes:**
  - `ix_detections_basin_detected_at` (`basin_id`, `detected_at_utc`)
  - `ix_detections_class_conf` (`detection_class`, `confidence_score`)
  - `ix_metocean_basin_observed_at` (`basin_id`, `observed_at_utc`)
  - `ix_drift_traj_run_hour` (`drift_run_id`, `forecast_hour`)
  - `ix_coastal_hotspots_basin_risk` (`basin_id`, `risk_category`)

---

## 4. Example PostGIS Spatial Queries

```sql
-- 1. Export Bay of Bengal plastic detections as GeoJSON Features
SELECT
  external_code,
  detection_class,
  confidence_score,
  ST_AsGeoJSON(boundary_geom)::json AS geometry
FROM detections
WHERE basin_id = 'bay_of_bengal'
  AND detection_class = 'plastic'
  AND confidence_score >= 0.80;

-- 2. Find coastal hotspots within 50 km of a detection's projected drift trajectory
SELECT
  h.sector_code,
  h.sector_name,
  h.risk_category,
  ST_Distance(h.location_geom::geography, r.trajectory_geom::geography) / 1000.0 AS distance_km
FROM coastal_hotspots h
JOIN drift_runs r ON r.run_code = 'OD-BOB-01-DEMO'
WHERE ST_DWithin(h.location_geom::geography, r.trajectory_geom::geography, 50000)
ORDER BY distance_km ASC;
```

---

## 5. Scientific & Data Provenance Conventions

1. **Candidate Aggregations vs. Polymer ID:** `detections` represent *candidate floating marine debris aggregations* inferred from optical/SAR signatures—never individual plastic objects or confirmed polymer identification.
2. **Simulated vs. Observed:** `drift_trajectories.is_simulated` explicitly marks modeled OpenDrift particle positions. `coastal_hotspots.estimated_beaching_probability` and `estimated_load_kg_per_km` are modeled risk estimates, not measured field plastic concentrations.
3. **Synthetic Seed Flag:** Demonstration records carry `is_synthetic=True` so they can never be confused with operational satellite passes.
4. **Explicit Units:** Every `metocean_observations` row stores explicit unit columns (`m/s`, `m`, `degC`) alongside `source_provider`.
