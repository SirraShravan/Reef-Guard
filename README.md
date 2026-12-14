# REEFGUARD

AI-oriented marine plastic debris detection, drift prediction, and coastal risk intelligence platform. The repository is also referred to in code and docs as **COASTWISE**.

REEFGUARD stores marine areas of interest, satellite scene metadata, candidate debris detections, met-ocean observations, drift-run records, and coastal risk sectors in PostgreSQL/PostGIS, and presents them on a MapLibre dashboard.

## Objectives and features

- Discover Sentinel-2 L2A scenes from the Copernicus Data Space Ecosystem (CDSE) STAC API and store scene metadata.
- Download selected Sentinel-2 raster bands when CDSE credentials are configured, inspect them, and derive spectral indices.
- Keep candidate debris records, coastal hotspots, met-ocean observations, and drift-run metadata in PostGIS.
- Show basins, detections, hotspots, currents, drift tracks, and spectral previews on an operational map.
- Answer operator questions from the database with explicit provenance tags.

## What is implemented

- FastAPI service (`backend/app`) with health, dashboard, basins, detections, hotspots, environment, drift-run, copilot, and satellite-scene routes.
- PostgreSQL 16 + PostGIS 3.4 via Docker Compose, SQLAlchemy models, Alembic migration, and an idempotent demonstration seed (`backend/scripts/seed.py`).
- CDSE STAC discovery and metadata ingestion. Raster bytes are not downloaded during discovery.
- Authenticated download and validation of Sentinel-2 L2A assets (B02, B03, B04, B06, B08, B11, SCL), plus raster metadata inspection. Native 20 m B06/B11 can be bilinearly aligned onto the existing 10 m B02 grid without modifying original JP2 files.
- Georeferenced Float32 **NDVI**, **NDWI**, and **FDI** GeoTIFFs and PNG previews from downloaded L2A surface reflectance.
- Sentinel-2 Scene Classification Layer (SCL) cloud, shadow, and invalid-pixel masking of those indices. Unmasked GeoTIFFs are kept.
- React + TypeScript + Vite + MapLibre dashboard that calls the API. `VITE_USE_MOCK_DATA=true` uses offline fixtures in `coastwise-frontend/src/data/mockMarineData.ts`. Failed live requests show an error and do not silently switch to mock data.

## Simulated outputs and future work

These pieces exist as schema, API records, or seeded demonstration data. They are not a completed operational model.

- **Detections** loaded by the seed script are synthetic (`is_synthetic: true`). There is no trained detector that turns rasters into confirmed plastic objects. NDVI, NDWI, and FDI are spectral indicators only.
- **Drift.** `POST /api/drift-runs` inserts a queued run and an anchor geometry. It does not execute OpenDrift and does not generate particle trajectories. Seeded tracks are demonstration records with `is_simulated: true`.
- **Copilot** formats deterministic answers from PostgreSQL. It does not call an external language model. `document_chunks` can store embeddings when `ENABLE_PGVECTOR=true`; retrieval-augmented generation is not wired up.
- **Met-ocean rows** are stored observations with provider and unit fields. There is no live Copernicus Marine, INCOIS, or ERA5 ingest service.
- **Sentinel-1 SAR** appears in the schema and map layer toggles. SAR processing is not implemented.
- **Coastal hotspot scores** in the seed are modeled demonstration priorities, not measured beach plastic concentrations.

## System architecture

```text
Copernicus Data Space (STAC + optional authenticated raster download)
        |
        v
FastAPI  ----  PostgreSQL 16 + PostGIS
  scenes, spectral indices, cloud mask
  basins, detections, hotspots, met-ocean, drift records, copilot
        |
        v
React + MapLibre dashboard (Vite)
```

Geometry is stored as SRID 4326 (longitude, latitude), matching GeoJSON and MapLibre.

## Technology stack

| Layer | Stack |
| :--- | :--- |
| API | Python, FastAPI, Pydantic, Uvicorn |
| Data | PostgreSQL 16, PostGIS 3.4, SQLAlchemy 2, GeoAlchemy2, Alembic, optional pgvector |
| Raster | rasterio, NumPy; CDSE STAC and OAuth password grant via httpx |
| Frontend | React 19, TypeScript, Vite, MapLibre GL, custom CSS tokens, Oxlint |
| Tests | pytest (backend); Vitest and Testing Library are installed on the frontend |

## Repository structure

```text
COASTWISE/
  README.md
  backend/
    app/                 FastAPI application, models, repositories, services
    migrations/          Alembic revisions
    scripts/             PostGIS init SQL and demonstration seed
    tests/               pytest suite
    docs/                API, schema, and local database notes
    docker-compose.yml   PostgreSQL/PostGIS
    requirements.txt
    .env.example
    data/satellite/      local Sentinel-2 downloads (gitignored)
    data/processed/      local derived rasters (gitignored)
  coastwise-frontend/
    src/                 dashboard, map, services, hooks
    docs/                API contracts and integration notes
    .env.example
```

Downloaded JP2 files and generated GeoTIFFs stay on disk and are excluded from Git. See `.gitignore`.

## PostgreSQL and PostGIS

Prerequisites: Docker Desktop (or Docker Engine with Compose v2), and Python 3.11+.

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
Copy-Item .env.example .env
docker compose up -d
.\.venv\Scripts\python.exe -m alembic upgrade head
$env:PYTHONPATH = "."
.\.venv\Scripts\python.exe scripts\seed.py
```

`docker compose up -d` starts `postgis/postgis:16-3.4` as `reefguard-postgis`, publishes port 5432, and mounts `scripts/init_postgis.sql`. Database files persist in the named volume `reefguard_pgdata`.

```powershell
docker compose ps
docker exec reefguard-postgis pg_isready -U reefguard -d reefguard_db
```

Stop the database and keep the volume:

```powershell
docker compose down
```

`docker compose down -v` also deletes `reefguard_pgdata`. More detail, including a port clash on 5432, is in [backend/docs/LOCAL_DATABASE_SETUP.md](backend/docs/LOCAL_DATABASE_SETUP.md). The table list is in [backend/docs/DATABASE_SCHEMA.md](backend/docs/DATABASE_SCHEMA.md).

Alembic reads `DATABASE_URL` from the environment (via `backend/.env`) and overrides the local default in `alembic.ini`.

## Environment variables

Copy the templates and edit the copies. Do not commit `.env` or `.env.txt`.

**Backend** (`backend/.env.example`):

| Variable | Purpose |
| :--- | :--- |
| `DATABASE_URL` | SQLAlchemy URL for PostgreSQL (`postgresql+psycopg://...`) |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `POSTGRES_PORT` | Docker Compose database settings. The example uses the local development password `reefguard_dev`. |
| `ENABLE_PGVECTOR` | `true` only when the pgvector extension is installed |
| `DB_ECHO` | SQLAlchemy SQL logging |
| `CDSE_STAC_URL`, `CDSE_COLLECTION_S2_L2A`, `CDSE_TIMEOUT_SECONDS` | Public STAC metadata discovery |
| `CDSE_TOKEN_URL`, `CDSE_USERNAME`, `CDSE_PASSWORD` | CDSE identity password grant. Required for raster download. Leave blank until you add your own account. |
| `SATELLITE_STORAGE_DIR` | Local directory for downloaded scenes (default `data/satellite`) |

Processed rasters are written under `data/processed` (`processed_storage_dir` in `app/core/config.py`).

**Frontend** (`coastwise-frontend/.env.example`):

| Variable | Purpose |
| :--- | :--- |
| `VITE_API_BASE_URL` | API origin including `/api` (default `http://127.0.0.1:8000/api`) |
| `VITE_USE_MOCK_DATA` | `false` for the live API, `true` for offline fixtures |
| `VITE_API_TIMEOUT_MS` | Request timeout (default 15000) |

## Run the applications

Backend (from `backend`, with `PYTHONPATH` set to `.` if imports fail):

```powershell
cd backend
.\.venv\Scripts\uvicorn.exe app.main:app --reload --host 127.0.0.1 --port 8000
```

Frontend:

```powershell
cd coastwise-frontend
npm install
Copy-Item .env.example .env
npm run dev
```

- Dashboard: http://localhost:5173/
- The API allows CORS from `http://localhost:5173` and `http://127.0.0.1:5173`.

## API documentation

- Swagger UI: http://127.0.0.1:8000/docs
- ReDoc: http://127.0.0.1:8000/redoc
- Written reference: [backend/docs/API_DOCUMENTATION.md](backend/docs/API_DOCUMENTATION.md)
- Frontend mapping: [coastwise-frontend/docs/FRONTEND_BACKEND_INTEGRATION.md](coastwise-frontend/docs/FRONTEND_BACKEND_INTEGRATION.md)

Main routes under `/api`:

| Method | Path | Role |
| :--- | :--- | :--- |
| `GET` | `/health` | API, PostgreSQL, and PostGIS version |
| `GET` | `/dashboard/summary` | Counts, including synthetic versus real provenance |
| `GET` | `/basins`, `/basins/{basin_id}` | Marine areas of interest |
| `GET` | `/detections`, `/detections/{detection_id}` | Candidate debris records |
| `GET` | `/hotspots` | Coastal accumulation risk sectors |
| `GET` | `/environment` | Stored met-ocean observations |
| `GET`/`POST` | `/drift-runs` | List or queue a drift-run record |
| `POST` | `/copilot/query` | Database-grounded answer |
| `GET`/`POST` | `/scenes` | List stored scenes or discover from CDSE STAC |
| `POST` | `/scenes/{scene_id}/assets/{asset_key}/download` | Download one raster asset |
| `POST` | `/scenes/{scene_id}/process-indices` | Write NDVI, NDWI, and FDI |
| `POST` | `/scenes/{scene_id}/process-cloud-mask` | Apply SCL masking |

`is_synthetic: true` marks seeded demonstration records. `is_simulated: true` marks modeled drift positions.

## Satellite acquisition and processing

1. **Discover.** `POST /api/scenes/discover` searches the public CDSE STAC API (`sentinel-2-l2a` by default) and stores footprint, time, cloud cover, and asset metadata. This step does not download imagery and does not create debris detections.
2. **Download.** `POST /api/scenes/{scene_id}/assets/{asset_key}/download` uses the CDSE OpenID password grant (`CDSE_USERNAME` / `CDSE_PASSWORD`) and writes JP2 files under `data/satellite/`. Missing or rejected credentials return an error and do not write a partial product as success.
3. **Inspect.** `GET /api/scenes/{scene_id}/assets/{asset_key}/inspect` reads CRS, bounds, size, and band metadata with rasterio.
4. **Indices.** `POST /api/scenes/{scene_id}/process-indices` converts L2A digital numbers to bottom-of-atmosphere surface reflectance (quantification value and BOA offset, or processing baseline) and writes Float32 GeoTIFFs plus PNG previews:
   - NDVI = `(B08 - B04) / (B08 + B04)`
   - NDWI (McFeeters) = `(B03 - B08) / (B03 + B08)`
   - FDI (10 m bands) = `B08 - [B04 + (B04 - B03) * ((842 - 665) / (665 - 560))]`
5. **Cloud mask.** `POST /api/scenes/{scene_id}/process-cloud-mask` resamples SCL (20 m) to the 10 m index grid with nearest neighbor and masks no-data, saturated, cloud shadow, medium/high cloud, thin cirrus, and snow/ice. Water (SCL class 6) is preserved.

Local products for scene `S2C_MSIL2A_20261213T051221_N0513_R019_T44QLE_20261213T080954` may already exist under `backend/data/` and are gitignored.

## Scientific limitations and data provenance

- Sentinel-2 L2A scenes come from the Copernicus Data Space Ecosystem. Scene and granule identifiers in stored metadata are the source of truth for a given acquisition.
- FDI, NDVI, and NDWI flag optical anomalies. Seaweed, foam, wakes, sun glint, and coastal surf can raise FDI. They are not polymer identification and are stored separately from detection tables.
- Sen2Cor SCL is an automated class map, not ground truth. Thin cloud, glint, and bright debris can be mislabeled.
- Seeded detections, hotspots, met-ocean rows, and drift tracks are demonstration data unless a record says otherwise (`is_synthetic` / `is_simulated`, and dashboard synthetic versus real counts).
- A queued drift run is not a physical forecast until an OpenDrift (or equivalent) execution writes trajectories.
- Coordinates are WGS84 longitude/latitude. Index rasters keep the source scene CRS and are previewed in WGS84 for the map.

## Tests and checks

Backend (live PostGIS tests skip when the database is down):

```powershell
cd backend
$env:PYTHONPATH = "."
.\.venv\Scripts\python.exe -m pytest -v
```

Frontend:

```powershell
cd coastwise-frontend
npm run lint
npm run build
```
