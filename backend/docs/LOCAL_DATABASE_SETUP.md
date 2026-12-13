# Local PostgreSQL + PostGIS Database Setup

This guide explains how to run the **REEFGUARD / COASTWISE** PostgreSQL 16 + PostGIS 3.4 database locally using Docker Compose.

---

## 1. Prerequisites

- **Docker Desktop** (or Docker Engine + Compose v2) installed and running.
- Python 3.11+ with the `backend/.venv` virtual environment created and dependencies installed:
  ```powershell
  cd "C:\Users\sirra shravan\OneDrive\Desktop\COASTWISE\backend"
  python -m venv .venv
  .\.venv\Scripts\pip.exe install -r requirements.txt
  ```
- Copy `.env.example` to `.env`:
  ```powershell
  Copy-Item .env.example .env
  ```

---

## 2. Start PostgreSQL + PostGIS

```powershell
cd "C:\Users\sirra shravan\OneDrive\Desktop\COASTWISE\backend"
docker compose up -d
```

Check container health (`pg_isready`):
```powershell
docker compose ps
docker exec reefguard-postgis pg_isready -U reefguard -d reefguard_db
```

---

## 3. Connect & Verify PostGIS Extension

Connect via `psql` inside the container:
```powershell
docker exec -it reefguard-postgis psql -U reefguard -d reefguard_db
```

Inside `psql`, verify PostGIS:
```sql
SELECT PostGIS_Version();
```

---

## 4. Apply Alembic Migrations

```powershell
cd "C:\Users\sirra shravan\OneDrive\Desktop\COASTWISE\backend"
.\.venv\Scripts\python.exe -m alembic upgrade head
```

---

## 5. Run Demonstration Seed Script

```powershell
cd "C:\Users\sirra shravan\OneDrive\Desktop\COASTWISE\backend"
$env:PYTHONPATH = "."
.\.venv\Scripts\python.exe scripts\seed.py
```

Running `scripts\seed.py` a second time is idempotent and inserts `0` duplicate rows.

---

## 6. Inspect Tables, Spatial Columns & GiST Indexes

Inside `psql`:
```sql
-- List all 13 tables
\dt

-- Inspect PostGIS geometry columns and SRID
SELECT f_table_name, f_geometry_column, srid, type
FROM geometry_columns
ORDER BY f_table_name;

-- Verify GiST spatial indexes
SELECT tablename, indexname, indexdef
FROM pg_indexes
WHERE schemaname = 'public' AND indexdef ILIKE '%USING gist%';
```

Run all tests (including live PostGIS spatial integration tests):
```powershell
cd "C:\Users\sirra shravan\OneDrive\Desktop\COASTWISE\backend"
.\.venv\Scripts\python.exe -m pytest -v
```

---

## 7. Shutdown & Persistent Volume Management

Stop the container while preserving database data in the named volume `reefguard_pgdata`:
```powershell
docker compose down
```

Stop the container **and delete** the persistent volume (`reefguard_pgdata`) for a clean reset:
```powershell
docker compose down -v
```

---

## 8. Troubleshooting

- **Port 5432 already in use:** Set `POSTGRES_PORT=5433` in `.env` and update `DATABASE_URL` to `localhost:5433`.
- **Authentication failed after changing `.env` credentials:** Named volume `reefguard_pgdata` retains the original password from first initialization; run `docker compose down -v` and `docker compose up -d` to reinitialize.
- **`PostGIS_Version()` missing:** Verify `scripts/init_postgis.sql` is mounted or run `CREATE EXTENSION IF NOT EXISTS postgis;` as superuser.
