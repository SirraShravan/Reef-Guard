# COASTWISE FastAPI Backend API Contracts

This document defines the REST API contracts expected by the COASTWISE frontend (`src/services/*` and `src/types/*`).

## Configuration

| Variable | Default | Description |
| :--- | :--- | :--- |
| `VITE_API_BASE_URL` | `http://localhost:8000` | Base URL for the FastAPI backend (no trailing slash). |
| `VITE_USE_MOCK_DATA` | `true` | `true` uses `src/data/mockMarineData.ts` via mock adapters; `false` calls FastAPI directly with **no silent fallback** on failure. |
| `VITE_API_TIMEOUT_MS` | `15000` | Request timeout in milliseconds enforced via `AbortController`. |

---

## Standard Error Response Format

All non-2xx responses should return JSON matching `ApiErrorDetail` (`src/types/api.ts`):

```json
{
  "code": "DETECTION_NOT_FOUND",
  "message": "Detection DET-2026-0842 not found in PostGIS catalog.",
  "status": 404,
  "details": {
    "detection_id": "DET-2026-0842"
  }
}
```

FastAPI's default `{ "detail": "..." }` is also parsed by `apiClient.ts` as a fallback message.

---

## Endpoints

### 1. Basins
#### `GET /api/basins`
Returns available marine AOI basins, active satellite pass metadata, and aggregated met-ocean telemetry.

**Response (`200 OK`):** `BasinRegion[]`
```json
[
  {
    "id": "bay_of_bengal",
    "name": "Bay of Bengal (East Coast)",
    "center": [82.4, 15.6],
    "zoom": 5.8,
    "activePass": "S2B_MSI_T44QKE · 05:12 UTC",
    "metOceanSummary": {
      "currentKnots": 1.42,
      "windKnots": 13.8,
      "waveHeightM": 1.6,
      "sstC": 28.4
    }
  }
]
```

---

### 2. Detections
#### `GET /api/detections`
Query PostGIS debris & look-alike detections.

**Query Parameters:**
- `basin` (optional): `bay_of_bengal | arabian_sea | andaman_sea`
- `classes` (optional): comma-separated `plastic,seaweed,foam,wave_glint`
- `min_confidence` (optional): float `0.0` – `1.0`
- `sensor` (optional): `Sentinel-2 MSI | Sentinel-1 SAR | Multi-Sensor Fusion`

**Response (`200 OK`):** `DetectionFeature[]`

#### `GET /api/detections/{id}`
Returns full metadata for a single detection (`DetectionFeature`).

#### `GET /api/detections/{id}/spectral`
Returns Sentinel-2 band reflectance and Sentinel-1 SAR indices (`SpectralProfileResponse`).

```json
{
  "detectionId": "DET-2026-0842",
  "sensor": "Multi-Sensor Fusion",
  "indices": {
    "fdi": 0.068,
    "ndvi": 0.24,
    "ndwi": -0.18,
    "sarVvDb": -11.4,
    "sarVhDb": -19.2
  },
  "spectralProfile": [
    { "band": "B2", "wavelengthNm": 490, "observed": 0.052, "plasticRef": 0.052, "seaweedRef": 0.038 }
  ]
}
```

---

### 3. OpenDrift Simulations
#### `GET /api/drift-runs`
**Query Parameters:** `basin` (optional), `detection_id` (optional)  
**Response (`200 OK`):** `DriftSimulationRun[]`

#### `GET /api/drift-runs/{id}`
**Response (`200 OK`):** `DriftSimulationRun`

#### `POST /api/drift-runs`
Triggers an OpenDrift `PlastDrift` simulation for a detection.

**Request Payload:**
```json
{
  "detection_id": "DET-2026-0842",
  "windage_factor": 0.015,
  "stokes_drift_enabled": true,
  "horizon_hours": 120,
  "particle_count": 2500
}
```
**Response (`200 OK` / `201 Created`):** `DriftSimulationRun`

---

### 4. Met-Ocean Vectors
#### `GET /api/metocean/vectors`
**Query Parameters:** `basin` (optional), `timestamp_utc` (optional, ISO 8601)  
**Response (`200 OK`):** `CurrentVectorPoint[]`

```json
[
  {
    "id": "cv-1",
    "coordinates": [81.6, 14.2],
    "speedMs": 0.68,
    "directionDeg": 250,
    "windSpeedMs": 7.1,
    "windDirDeg": 55,
    "source": "Copernicus Marine"
  }
]
```

---

### 5. Coastal Risk Hotspots
#### `GET /api/hotspots`
**Query Parameters:** `basin` (optional), `priority` (`P1 | P2 | P3`), `verification_status` (optional)  
**Response (`200 OK`):** `CoastalHotspot[]`

#### `PATCH /api/hotspots/{id}/status`
Updates field verification & cleanup dispatch status in PostGIS.

**Request Payload:**
```json
{
  "verification_status": "Field Team Dispatched"
}
```
**Response (`200 OK`):** Updated `CoastalHotspot`

---

### 6. AI Analyst (RAG + MCP)
#### `POST /api/copilot/query`
Queries the situation-aware RAG + MCP assistant.

**Request Payload:**
```json
{
  "query": "Which P1 coastal sectors face stranding in the next 48h?",
  "basin_id": "bay_of_bengal",
  "forecast_hour": 48,
  "selected_detection_id": "DET-2026-0842",
  "selected_hotspot_id": null
}
```

**Response (`200 OK`):** `CopilotQueryResponse`
```json
{
  "message": {
    "id": "msg-1734000000",
    "role": "assistant",
    "timestamp": "05:24 UTC",
    "content": "...",
    "mcpCalls": [
      {
        "server": "coastwise-opendrift",
        "tool": "rank_coastal_stranding",
        "querySummary": "basin='bay_of_bengal', horizon=72h",
        "latencyMs": 47,
        "recordCount": 3
      }
    ],
    "citations": [
      {
        "id": "cit-1",
        "title": "Sentinel-2 Floating Debris Index (FDI) for Marine Plastic Detection",
        "source": "Biermann et al., Scientific Reports",
        "year": 2020,
        "relevance": "..."
      }
    ],
    "actions": [
      { "label": "Fly to HS-BOB-01", "type": "fly_to_hotspot", "targetId": "HS-BOB-01" }
    ]
  }
}
```

---

## GeoJSON Conventions

All geospatial coordinates use **WGS84 (`EPSG:4326`)** in `[longitude, latitude]` order:
- `DetectionFeature.coordinates`: `[lon, lat]` centroid
- `DetectionFeature.polygon`: closed ring `[[lon, lat], ...]`
- `CoastalHotspot.coastlineSegment`: `LineString` coordinate array `[[lon, lat], ...]`
- `DriftSimulationRun.trajectoryLine`: `LineString` coordinate array `[[lon, lat], ...]`
