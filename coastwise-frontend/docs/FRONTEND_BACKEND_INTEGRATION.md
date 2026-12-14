# Frontend–Backend Integration Guide

This document describes how the React + TypeScript + MapLibre frontend connects to the **REEFGUARD / COASTWISE** FastAPI + PostgreSQL/PostGIS backend.

---

## 1. Environment Configuration

Create or edit `coastwise-frontend/.env`:

```env
VITE_API_BASE_URL=http://127.0.0.1:8000/api
VITE_USE_MOCK_DATA=false
VITE_API_TIMEOUT_MS=15000
```

- **`VITE_USE_MOCK_DATA=false`**: Routes all data hooks through `apiClient.ts` to the FastAPI backend. If an API call fails, the UI displays an explicit error banner with a **Retry** button and **never** silently falls back to mock data.
- **`VITE_USE_MOCK_DATA=true`**: Uses `src/data/mockMarineData.ts` for offline UI development.

---

## 2. Startup Commands

### Terminal 1 — FastAPI Backend
```powershell
cd "C:\Users\sirra shravan\OneDrive\Desktop\COASTWISE\backend"
.\.venv\Scripts\uvicorn.exe app.main:app --reload --host 127.0.0.1 --port 8000
```
- Swagger Docs: http://127.0.0.1:8000/docs

### Terminal 2 — React + Vite Frontend
```powershell
cd "C:\Users\sirra shravan\OneDrive\Desktop\COASTWISE\coastwise-frontend"
npm run dev
```
- Frontend UI: http://localhost:5173/

---

## 3. Service & Endpoint Mapping

| Frontend Service | Hook(s) | FastAPI Endpoint |
| :--- | :--- | :--- |
| `dashboardService.ts` | `useBackendHealth`, `useDashboardSummary` | `GET /api/health`, `GET /api/dashboard/summary` |
| `basinService.ts` | `useBasins` | `GET /api/basins` |
| `detectionService.ts` | `useDetections`, `useDetectionDetails` | `GET /api/detections`, `GET /api/detections/{id}` |
| `hotspotService.ts` | `useHotspots` | `GET /api/hotspots` |
| `environmentService.ts` | `useMetoceanVectors` | `GET /api/environment` |
| `driftService.ts` | `useDriftRuns` | `GET /api/drift-runs`, `GET /api/drift-runs/{run_id}` |
| `sceneService.ts` | `LayerAndFilterPanel` | Scene STAC assets, download/inspect (B02, B03, B04, B06, B08, B11, SCL), indices, cloud mask, B06/B11 10 m alignment |

---

## 4. Data Provenance & Safety

- `CommandHeader` displays `POSTGIS LIVE`, `API ERROR`, or `MOCK MODE` alongside database summary counts (`synthetic_detections` vs. `real_detections`).
- `InspectorPanel` displays `SYNTHETIC DEMO` vs. `REAL OBS` badges based on `is_synthetic`.
- `drift_trajectories` carry `is_simulated: true` to distinguish modeled OpenDrift trajectories from observed satellite detections.
