import React, { useEffect, useRef, useState } from 'react';
import { maplibregl } from '../lib/maplibre';
import { AlertTriangle, Loader2, RotateCcw } from 'lucide-react';
import type {
  ActiveSpectralOverlay,
  BasinRegion,
  CoastalHotspot,
  CurrentVectorPoint,
  DetectionFeature,
  DriftSimulationRun,
  LayerVisibilityState,
} from '../types/coastwise';
import { API_BASE_URL } from '../services/apiClient';
import { CLASS_META, PRIORITY_META } from '../utils/classificationMeta';
import type { CoastalGeoJsonPolygon } from '../types/coastal';
import type { FloatingCandidateSummary } from '../types/scene';

type GeoJsonGeometry =
  | { type: 'Point'; coordinates: [number, number] }
  | { type: 'LineString'; coordinates: [number, number][] }
  | { type: 'Polygon'; coordinates: [number, number][][] }
  | { type: 'MultiPolygon'; coordinates: [number, number][][][] };

interface GeoJsonFeature {
  type: 'Feature';
  properties: Record<string, unknown>;
  geometry: GeoJsonGeometry;
}

interface GeoJsonFeatureCollection {
  type: 'FeatureCollection';
  features: GeoJsonFeature[];
}

interface MarineMapCanvasProps {
  activeBasin: BasinRegion;
  detections: DetectionFeature[];
  hotspots: CoastalHotspot[];
  driftRuns: DriftSimulationRun[];
  currentVectors: CurrentVectorPoint[];
  layers: LayerVisibilityState;
  forecastHour: number;
  selectedDetectionId: string | null;
  selectedHotspotId: string | null;
  flyToTarget: { coordinates: [number, number]; zoom?: number; ts: number } | null;
  onSelectDetection: (det: DetectionFeature) => void;
  onSelectHotspot: (hs: CoastalHotspot) => void;
  leftPanelCollapsed?: boolean;
  isDataLoading?: boolean;
  isolatedDriftDetectionId?: string | null;
  activeSpectralOverlay?: ActiveSpectralOverlay | null;
  onClearSpectralOverlay?: () => void;
  candidates?: FloatingCandidateSummary[];
  candidatesVisible?: boolean;
  selectedCandidateId?: string | null;
  onSelectCandidate?: (candidate: FloatingCandidateSummary) => void;
  coastalAoiGeometry?: CoastalGeoJsonPolygon | null;
  coastalSceneFootprint?: CoastalGeoJsonPolygon | null;
}

const CARTO_DARK_GL_STYLE =
  'https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json';

const FALLBACK_COASTLINE_GEOJSON: GeoJsonFeatureCollection = {
  type: 'FeatureCollection',
  features: [
    // Simplified Indian Peninsula & Bay of Bengal / Arabian Sea coastline fallback
    {
      type: 'Feature',
      properties: { name: 'Indian Subcontinent' },
      geometry: {
        type: 'Polygon',
        coordinates: [
          [
            [68.2, 23.8],
            [70.1, 22.8],
            [72.6, 21.4],
            [72.8, 19.1],
            [73.3, 17.0],
            [74.2, 14.8],
            [75.8, 11.4],
            [76.9, 8.9],
            [77.5, 8.1],
            [79.2, 9.3],
            [79.8, 10.8],
            [80.3, 13.1],
            [80.1, 15.2],
            [81.1, 15.8],
            [82.3, 16.6],
            [83.3, 17.7],
            [85.2, 19.3],
            [86.8, 20.6],
            [88.2, 21.6],
            [90.5, 22.2],
            [92.2, 21.0],
            [94.2, 18.0],
            [94.8, 16.0],
            [96.8, 16.4],
            [98.2, 12.5],
            [98.2, 25.5],
            [68.2, 25.5],
            [68.2, 23.8],
          ],
        ],
      },
    },
    // Sri Lanka
    {
      type: 'Feature',
      properties: { name: 'Sri Lanka' },
      geometry: {
        type: 'Polygon',
        coordinates: [
          [
            [79.8, 9.7],
            [81.2, 8.6],
            [81.8, 7.2],
            [81.2, 6.1],
            [80.1, 6.0],
            [79.7, 7.5],
            [79.8, 9.7],
          ],
        ],
      },
    },
    // Andaman & Nicobar Islands simplified chain
    {
      type: 'Feature',
      properties: { name: 'Andaman & Nicobar' },
      geometry: {
        type: 'Polygon',
        coordinates: [
          [
            [92.7, 13.4],
            [93.1, 13.3],
            [92.8, 11.6],
            [92.6, 10.5],
            [92.5, 11.9],
            [92.7, 13.4],
          ],
        ],
      },
    },
  ],
};

const buildGraticuleGeoJson = (): GeoJsonFeatureCollection => {
  const features: GeoJsonFeature[] = [];
  for (let lon = 60; lon <= 104; lon += 2) {
    features.push({
      type: 'Feature',
      properties: {},
      geometry: {
        type: 'LineString',
        coordinates: [
          [lon, 0],
          [lon, 28],
        ],
      },
    });
  }
  for (let lat = 2; lat <= 26; lat += 2) {
    features.push({
      type: 'Feature',
      properties: {},
      geometry: {
        type: 'LineString',
        coordinates: [
          [60, lat],
          [104, lat],
        ],
      },
    });
  }
  return { type: 'FeatureCollection', features };
};

const vectorWithArrowheadFeatures = (
  id: string,
  origin: [number, number],
  dirDeg: number,
  speed: number,
  scale: number
): GeoJsonFeature[] => {
  const rad = ((90 - dirDeg) * Math.PI) / 180;
  const len = Math.max(0.22, speed * scale);
  const tip: [number, number] = [
    origin[0] + Math.cos(rad) * len,
    origin[1] + Math.sin(rad) * len,
  ];
  const headLen = Math.min(0.11, len * 0.34);
  const leftAngle = rad + Math.PI * 0.82;
  const rightAngle = rad - Math.PI * 0.82;

  return [
    {
      type: 'Feature',
      properties: { id },
      geometry: { type: 'LineString', coordinates: [origin, tip] },
    },
    {
      type: 'Feature',
      properties: { id: `${id}-head-l` },
      geometry: {
        type: 'LineString',
        coordinates: [
          tip,
          [tip[0] + Math.cos(leftAngle) * headLen, tip[1] + Math.sin(leftAngle) * headLen],
        ],
      },
    },
    {
      type: 'Feature',
      properties: { id: `${id}-head-r` },
      geometry: {
        type: 'LineString',
        coordinates: [
          tip,
          [tip[0] + Math.cos(rightAngle) * headLen, tip[1] + Math.sin(rightAngle) * headLen],
        ],
      },
    },
  ];
};

export const MarineMapCanvas: React.FC<MarineMapCanvasProps> = ({
  activeBasin,
  detections,
  hotspots,
  driftRuns,
  currentVectors,
  layers,
  forecastHour,
  selectedDetectionId,
  selectedHotspotId,
  flyToTarget,
  onSelectDetection,
  onSelectHotspot,
  leftPanelCollapsed = false,
  isDataLoading = false,
  isolatedDriftDetectionId = null,
  activeSpectralOverlay = null,
  onClearSpectralOverlay,
  candidates = [],
  candidatesVisible = true,
  selectedCandidateId = null,
  onSelectCandidate,
  coastalAoiGeometry = null,
  coastalSceneFootprint = null,
}) => {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const [mapReady, setMapReady] = useState(false);
  const [basemapLoading, setBasemapLoading] = useState(true);
  const [styleRevision, setStyleRevision] = useState(0);
  const [mapRetryKey, setMapRetryKey] = useState(0);
  const [tileError, setTileError] = useState<string | null>(null);
  const usingFallbackStyleRef = useRef(false);
  const [cursorCoords, setCursorCoords] = useState<[number, number]>([
    activeBasin.center[0],
    activeBasin.center[1],
  ]);
  const [zoomLevel, setZoomLevel] = useState<number>(activeBasin.zoom);

  const detectionsRef = useRef(detections);
  const hotspotsRef = useRef(hotspots);
  const candidatesRef = useRef(candidates);
  const onSelectCandidateRef = useRef(onSelectCandidate);

  useEffect(() => {
    detectionsRef.current = detections;
    hotspotsRef.current = hotspots;
    candidatesRef.current = candidates;
    onSelectCandidateRef.current = onSelectCandidate;
  }, [detections, hotspots, candidates, onSelectCandidate]);

  // Initialize MapLibre instance
  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const addSourceSafe = (
      map: maplibregl.Map,
      id: string,
      source: maplibregl.SourceSpecification
    ) => {
      if (!map.getSource(id)) {
        map.addSource(id, source);
      }
    };

    const addLayerSafe = (
      map: maplibregl.Map,
      layer: maplibregl.LayerSpecification
    ) => {
      if (!map.getLayer(layer.id)) {
        map.addLayer(layer);
      }
    };

    const ensureOverlayLayers = (map: maplibregl.Map) => {
      // 1. Graticule
      addSourceSafe(map, 'graticule-src', {
        type: 'geojson',
        data: buildGraticuleGeoJson() as unknown as maplibregl.GeoJSONSourceSpecification['data'],
      });
      addLayerSafe(map, {
        id: 'graticule-layer',
        type: 'line',
        source: 'graticule-src',
        paint: {
          'line-color': 'rgba(56, 189, 248, 0.08)',
          'line-width': 1,
          'line-dasharray': [2, 4],
        },
      });

      // 2. Ocean Currents & Wind Vectors
      addSourceSafe(map, 'currents-src', {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      });
      addLayerSafe(map, {
        id: 'currents-layer',
        type: 'line',
        source: 'currents-src',
        paint: {
          'line-color': '#38bdf8',
          'line-width': 2,
          'line-opacity': 0.65,
        },
      });

      addSourceSafe(map, 'wind-src', {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      });
      addLayerSafe(map, {
        id: 'wind-layer',
        type: 'line',
        source: 'wind-src',
        paint: {
          'line-color': '#94a9c9',
          'line-width': 1.5,
          'line-dasharray': [2, 2],
          'line-opacity': 0.55,
        },
      });

      // 3. OpenDrift Uncertainty + Trajectory + Particles
      addSourceSafe(map, 'drift-uncertainty-src', {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      });
      addLayerSafe(map, {
        id: 'drift-uncertainty-fill',
        type: 'fill',
        source: 'drift-uncertainty-src',
        paint: {
          'fill-color': '#f59e0b',
          'fill-opacity': 0.11,
        },
      });
      addLayerSafe(map, {
        id: 'drift-uncertainty-outline',
        type: 'line',
        source: 'drift-uncertainty-src',
        paint: {
          'line-color': '#f59e0b',
          'line-width': 1,
          'line-dasharray': [3, 3],
          'line-opacity': 0.5,
        },
      });

      addSourceSafe(map, 'drift-traj-src', {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      });
      addLayerSafe(map, {
        id: 'drift-traj-layer',
        type: 'line',
        source: 'drift-traj-src',
        paint: {
          'line-color': '#fbbf24',
          'line-width': 2,
          'line-dasharray': [4, 3],
          'line-opacity': 0.78,
        },
      });

      addSourceSafe(map, 'drift-particles-src', {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      });
      addLayerSafe(map, {
        id: 'drift-particles-layer',
        type: 'circle',
        source: 'drift-particles-src',
        paint: {
          'circle-radius': 3.2,
          'circle-color': [
            'match',
            ['get', 'status'],
            'stranded',
            '#ef4444',
            'stranding_risk',
            '#f59e0b',
            '#38bdf8',
          ],
          'circle-opacity': 0.85,
          'circle-stroke-width': 0.6,
          'circle-stroke-color': '#040911',
        },
      });

      // 4. Coastal Risk Corridors & Hotspots
      addSourceSafe(map, 'coastal-risk-src', {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      });
      addLayerSafe(map, {
        id: 'coastal-risk-lines',
        type: 'line',
        source: 'coastal-risk-src',
        filter: ['==', ['geometry-type'], 'LineString'],
        paint: {
          'line-color': ['get', 'color'],
          'line-width': ['case', ['get', 'selected'], 7, 5],
          'line-opacity': 0.9,
        },
      });
      addLayerSafe(map, {
        id: 'coastal-risk-points',
        type: 'circle',
        source: 'coastal-risk-src',
        filter: ['==', ['geometry-type'], 'Point'],
        paint: {
          'circle-radius': ['case', ['get', 'selected'], 11, 8],
          'circle-color': ['get', 'color'],
          'circle-opacity': 0.28,
          'circle-stroke-width': 2,
          'circle-stroke-color': ['get', 'color'],
        },
      });

      // 5. Detections (Polygons + Centroids)
      addSourceSafe(map, 'detections-poly-src', {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      });
      addLayerSafe(map, {
        id: 'detections-poly-fill',
        type: 'fill',
        source: 'detections-poly-src',
        paint: {
          'fill-color': ['get', 'color'],
          'fill-opacity': ['case', ['get', 'selected'], 0.42, 0.24],
        },
      });
      addLayerSafe(map, {
        id: 'detections-poly-outline',
        type: 'line',
        source: 'detections-poly-src',
        paint: {
          'line-color': ['get', 'color'],
          'line-width': ['case', ['get', 'selected'], 2.5, 1.5],
        },
      });

      // 5b. Heuristic Potential Floating Material Candidates (distinct from verified detections)
      addSourceSafe(map, 'floating-candidates-src', {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      });
      addLayerSafe(map, {
        id: 'floating-candidates-fill',
        type: 'fill',
        source: 'floating-candidates-src',
        paint: {
          'fill-color': ['case', ['get', 'selected'], '#fde047', '#f59e0b'],
          'fill-opacity': ['case', ['get', 'selected'], 0.55, 0.32],
        },
      });
      addLayerSafe(map, {
        id: 'floating-candidates-outline',
        type: 'line',
        source: 'floating-candidates-src',
        paint: {
          'line-color': ['case', ['get', 'selected'], '#fef08a', '#fbbf24'],
          'line-width': ['case', ['get', 'selected'], 2.6, 1.4],
          'line-dasharray': [2, 1.5],
        },
      });

      // 5c. Selected Coastal AOI & Scene Footprint (Milestone 3.6)
      addSourceSafe(map, 'coastal-aoi-src', {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      });
      addLayerSafe(map, {
        id: 'coastal-aoi-outline',
        type: 'line',
        source: 'coastal-aoi-src',
        paint: {
          'line-color': '#38bdf8',
          'line-width': 2,
          'line-dasharray': [4, 2],
        },
      });

      addSourceSafe(map, 'coastal-scene-footprint-src', {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      });
      addLayerSafe(map, {
        id: 'coastal-scene-footprint-outline',
        type: 'line',
        source: 'coastal-scene-footprint-src',
        paint: {
          'line-color': '#2dd4bf',
          'line-width': 1.8,
        },
      });

      addSourceSafe(map, 'detections-pt-src', {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      });
      addLayerSafe(map, {
        id: 'detections-pt-glow',
        type: 'circle',
        source: 'detections-pt-src',
        paint: {
          'circle-radius': ['case', ['get', 'selected'], 16, 11],
          'circle-color': ['get', 'color'],
          'circle-opacity': ['case', ['get', 'selected'], 0.28, 0.14],
        },
      });
      addLayerSafe(map, {
        id: 'detections-pt-core',
        type: 'circle',
        source: 'detections-pt-src',
        paint: {
          'circle-radius': ['case', ['get', 'selected'], 6.5, 5],
          'circle-color': ['get', 'color'],
          'circle-stroke-width': 1.5,
          'circle-stroke-color': '#ffffff',
        },
      });
    };

    const map = new maplibregl.Map({
      container: containerRef.current,
      style: CARTO_DARK_GL_STYLE,
      center: activeBasin.center,
      zoom: activeBasin.zoom,
      minZoom: 3,
      maxZoom: 15,
      attributionControl: false,
    });

    map.addControl(new maplibregl.NavigationControl({ showCompass: true }), 'bottom-right');
    map.addControl(new maplibregl.ScaleControl({ maxWidth: 110, unit: 'metric' }), 'bottom-right');

    map.on('mousemove', (e: maplibregl.MapMouseEvent) => {
      setCursorCoords([e.lngLat.lng, e.lngLat.lat]);
    });
    map.on('zoom', () => {
      setZoomLevel(map.getZoom());
    });
    const activateFallbackStyle = (reason: string) => {
      if (usingFallbackStyleRef.current) return;
      usingFallbackStyleRef.current = true;
      setTileError(reason);
      setBasemapLoading(false);
      map.setStyle({
        version: 8,
        sources: {
          'fallback-coastline': {
            type: 'geojson',
            data: FALLBACK_COASTLINE_GEOJSON as unknown as maplibregl.GeoJSONSourceSpecification['data'],
          },
        },
        layers: [
          {
            id: 'ocean-void-bg',
            type: 'background',
            paint: { 'background-color': '#040911' },
          },
          {
            id: 'fallback-coast-fill',
            type: 'fill',
            source: 'fallback-coastline',
            paint: { 'fill-color': '#091426' },
          },
          {
            id: 'fallback-coast-line',
            type: 'line',
            source: 'fallback-coastline',
            paint: {
              'line-color': 'rgba(56, 189, 248, 0.35)',
              'line-width': 1.4,
            },
          },
        ],
      });
    };

    let styleLoaded = false;
    const styleTimeoutId = window.setTimeout(() => {
      if (!styleLoaded && !usingFallbackStyleRef.current) {
        console.error('[MapLibre Timeout] CARTO Dark Matter GL style did not load within 8s:', CARTO_DARK_GL_STYLE);
        activateFallbackStyle('CARTO basemap timed out — fallback coastal shelf active.');
      }
    }, 8000);

    map.on('error', (evt: maplibregl.ErrorEvent & { sourceId?: string; tile?: { tileID?: { canonical?: unknown } } }) => {
      const errName = (evt?.error as { name?: string } | undefined)?.name ?? '';
      const msg = evt?.error?.message?.toLowerCase() ?? '';
      if (errName === 'AbortError' || msg.includes('abort')) {
        return;
      }
      console.error('[MapLibre Error]', {
        sourceId: evt?.sourceId,
        message: evt?.error?.message,
        tile: evt?.tile?.tileID?.canonical,
        error: evt?.error,
      });

      if (!styleLoaded && !usingFallbackStyleRef.current) {
        window.clearTimeout(styleTimeoutId);
        activateFallbackStyle(
          `CARTO basemap error (${evt?.error?.message || 'network failure'}) — fallback coastal shelf active.`
        );
      } else if (evt?.sourceId && msg) {
        setTileError(`Source '${evt.sourceId}' warning: ${evt.error?.message}`);
      } else if (msg) {
        setTileError(`Map warning: ${evt.error?.message}`);
      }
    });

    map.on('style.load', () => {
      styleLoaded = true;
      window.clearTimeout(styleTimeoutId);
      console.debug('[MapLibre] style.load fired');
      map.resize();
      ensureOverlayLayers(map);
      setBasemapLoading(false);
      setMapReady(true);
      setStyleRevision((r) => r + 1);
    });

    map.on('load', () => {
      console.debug('[MapLibre] load fired');
      setBasemapLoading(false);
      setMapReady(true);
    });

    map.on('sourcedata', (evt: maplibregl.MapSourceDataEvent) => {
      if (evt.isSourceLoaded && evt.sourceId === 'protomaps') {
        setBasemapLoading(false);
      }
    });

    map.on('idle', () => {
      setBasemapLoading(false);
    });

    // Click & Hover handlers attached once
    const handleDetectionClick = (e: maplibregl.MapLayerMouseEvent) => {
      const id = e.features?.[0]?.properties?.id;
      const found = detectionsRef.current.find((d) => d.id === id);
      if (found) onSelectDetection(found);
    };
    map.on('click', 'detections-pt-core', handleDetectionClick);
    map.on('click', 'detections-poly-fill', handleDetectionClick);

    const handleHotspotClick = (e: maplibregl.MapLayerMouseEvent) => {
      const id = e.features?.[0]?.properties?.id;
      const found = hotspotsRef.current.find((h) => h.id === id);
      if (found) onSelectHotspot(found);
    };
    map.on('click', 'coastal-risk-points', handleHotspotClick);
    map.on('click', 'coastal-risk-lines', handleHotspotClick);

    const hoverPopup = new maplibregl.Popup({
      closeButton: false,
      closeOnClick: false,
      offset: 12,
    });

    const showDetectionTooltip = (e: maplibregl.MapLayerMouseEvent) => {
      map.getCanvas().style.cursor = 'pointer';
      const id = e.features?.[0]?.properties?.id;
      const det = detectionsRef.current.find((d) => d.id === id);
      if (!det) return;
      const meta = CLASS_META[det.classification];
      hoverPopup
        .setLngLat(e.lngLat)
        .setHTML(
          `<div style="font-size:11px;line-height:1.4">
            <div style="font-family:JetBrains Mono,monospace;font-size:10px;color:${meta.color};font-weight:700">${det.id} · ${meta.shortLabel} (${Math.round(det.confidence * 100)}%)</div>
            <div style="font-weight:600;margin-top:2px">${det.name}</div>
            <div style="font-size:10px;color:#94a9c9;margin-top:2px">${det.sensor} · ${(det.areaM2 / 10000).toFixed(2)} ha</div>
          </div>`
        )
        .addTo(map);
    };

    const showHotspotTooltip = (e: maplibregl.MapLayerMouseEvent) => {
      map.getCanvas().style.cursor = 'pointer';
      const id = e.features?.[0]?.properties?.id;
      const hs = hotspotsRef.current.find((h) => h.id === id);
      if (!hs) return;
      const pMeta = PRIORITY_META[hs.priority];
      hoverPopup
        .setLngLat(e.lngLat)
        .setHTML(
          `<div style="font-size:11px;line-height:1.4">
            <div style="font-family:JetBrains Mono,monospace;font-size:10px;color:${pMeta.color};font-weight:700">${pMeta.label} · ${Math.round(hs.strandingProbability * 100)}% Stranding</div>
            <div style="font-weight:600;margin-top:2px">${hs.sectorName}</div>
            <div style="font-size:10px;color:#94a9c9;margin-top:2px">ETA ${hs.predictedArrivalWindow} · ${hs.estimatedLoadKgPerKm} kg/km</div>
          </div>`
        )
        .addTo(map);
    };

    const hideTooltip = () => {
      map.getCanvas().style.cursor = '';
      hoverPopup.remove();
    };

    map.on('mouseenter', 'detections-pt-core', showDetectionTooltip);
    map.on('mouseenter', 'detections-poly-fill', showDetectionTooltip);
    map.on('mouseleave', 'detections-pt-core', hideTooltip);
    map.on('mouseleave', 'detections-poly-fill', hideTooltip);

    map.on('mouseenter', 'coastal-risk-points', showHotspotTooltip);
    map.on('mouseenter', 'coastal-risk-lines', showHotspotTooltip);
    map.on('mouseleave', 'coastal-risk-points', hideTooltip);
    map.on('mouseleave', 'coastal-risk-lines', hideTooltip);

    const handleCandidateClick = (e: maplibregl.MapLayerMouseEvent) => {
      const id = e.features?.[0]?.properties?.candidate_id;
      const found = candidatesRef.current.find((c) => c.candidate_id === id);
      if (found) onSelectCandidateRef.current?.(found);
    };

    const showCandidateTooltip = (e: maplibregl.MapLayerMouseEvent) => {
      map.getCanvas().style.cursor = 'pointer';
      const id = e.features?.[0]?.properties?.candidate_id;
      const cand = candidatesRef.current.find((c) => c.candidate_id === id);
      if (!cand) return;
      hoverPopup
        .setLngLat(e.lngLat)
        .setHTML(
          `<div style="font-size:11px;line-height:1.4;max-width:240px">
            <div style="font-family:JetBrains Mono,monospace;font-size:10px;color:#fbbf24;font-weight:700">${cand.candidate_id} · HEURISTIC CANDIDATE</div>
            <div style="font-size:10px;color:#e2e8f0;margin-top:2px">Area: ${cand.estimated_area_m2.toFixed(0)} m² (${cand.estimated_area_ha.toFixed(3)} ha) · ${cand.pixel_count} px</div>
            <div style="font-size:10px;color:#94a9c9;margin-top:2px">Mean FDI: ${cand.mean_fdi_standard.toFixed(4)} · Ambiguity: ${cand.mean_spectral_ambiguity.toFixed(2)}</div>
            <div style="font-size:9px;color:#94a3b8;margin-top:3px">Not a confirmed plastic detection.</div>
          </div>`
        )
        .addTo(map);
    };

    map.on('click', 'floating-candidates-fill', handleCandidateClick);
    map.on('mouseenter', 'floating-candidates-fill', showCandidateTooltip);
    map.on('mouseleave', 'floating-candidates-fill', hideTooltip);

    mapRef.current = map;

    return () => {
      window.clearTimeout(styleTimeoutId);
      hoverPopup.remove();
      map.remove();
      mapRef.current = null;
      setMapReady(false);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mapRetryKey]);

  const prevBasinIdRef = useRef(activeBasin.id);

  // Fly to basin only when activeBasin.id changes
  useEffect(() => {
    if (prevBasinIdRef.current === activeBasin.id) return;
    prevBasinIdRef.current = activeBasin.id;
    const map = mapRef.current;
    if (!map) return;
    map.flyTo({
      center: activeBasin.center,
      zoom: activeBasin.zoom,
      duration: 1100,
      essential: true,
    });
  }, [activeBasin.id, activeBasin.center, activeBasin.zoom]);

  // Fly to specific feature when requested
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !flyToTarget) return;
    map.flyTo({
      center: flyToTarget.coordinates,
      zoom: flyToTarget.zoom ?? 8.2,
      duration: 950,
      essential: true,
    });
  }, [flyToTarget]);

  // Sync GeoJSON data & layer visibility
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady || !map.getSource('detections-pt-src')) return;

    // Filter detections by sensor layer toggles
    const visibleDetections = detections.filter((d) => {
      if (d.sensor === 'Sentinel-2 MSI') return layers.sentinel2Optical;
      if (d.sensor === 'Sentinel-1 SAR') return layers.sentinel1Sar;
      return layers.sentinel2Optical || layers.sentinel1Sar;
    });

    const polyFeatures: GeoJsonFeature[] = visibleDetections.map((d) => ({
      type: 'Feature',
      properties: {
        id: d.id,
        color: CLASS_META[d.classification].color,
        selected: d.id === selectedDetectionId,
      },
      geometry: {
        type: 'Polygon',
        coordinates: [d.polygon],
      },
    }));

    const ptFeatures: GeoJsonFeature[] = visibleDetections.map((d) => ({
      type: 'Feature',
      properties: {
        id: d.id,
        color: CLASS_META[d.classification].color,
        selected: d.id === selectedDetectionId,
      },
      geometry: {
        type: 'Point',
        coordinates: d.coordinates,
      },
    }));

    (map.getSource('detections-poly-src') as maplibregl.GeoJSONSource)?.setData({
      type: 'FeatureCollection',
      features: polyFeatures,
    });
    (map.getSource('detections-pt-src') as maplibregl.GeoJSONSource)?.setData({
      type: 'FeatureCollection',
      features: ptFeatures,
    });

    // Coastal risk corridors
    const riskFeatures: GeoJsonFeature[] = [];
    if (layers.coastalRiskZones) {
      hotspots.forEach((hs) => {
        const color =
          hs.priority === 'P1' ? '#ef4444' : hs.priority === 'P2' ? '#f59e0b' : '#06b6d4';
        riskFeatures.push({
          type: 'Feature',
          properties: { id: hs.id, color, selected: hs.id === selectedHotspotId },
          geometry: { type: 'LineString', coordinates: hs.coastlineSegment },
        });
        riskFeatures.push({
          type: 'Feature',
          properties: { id: hs.id, color, selected: hs.id === selectedHotspotId },
          geometry: { type: 'Point', coordinates: hs.coordinates },
        });
      });
    }
    (map.getSource('coastal-risk-src') as maplibregl.GeoJSONSource)?.setData({
      type: 'FeatureCollection',
      features: riskFeatures,
    });

    // OpenDrift Plumes
    const trajFeatures: GeoJsonFeature[] = [];
    const particleFeatures: GeoJsonFeature[] = [];
    const uncertaintyFeatures: GeoJsonFeature[] = [];

    if (layers.openDriftPlumes) {
      const runsToRender = isolatedDriftDetectionId
        ? driftRuns.filter((r) => r.detectionId === isolatedDriftDetectionId)
        : driftRuns;
      runsToRender.forEach((run) => {
        trajFeatures.push({
          type: 'Feature',
          properties: { runId: run.runId },
          geometry: { type: 'LineString', coordinates: run.trajectoryLine },
        });
        const snap =
          run.snapshots.find((s) => s.forecastHour === forecastHour) ?? run.snapshots[0];
        if (snap) {
          if (snap.uncertaintyPolygon) {
            uncertaintyFeatures.push({
              type: 'Feature',
              properties: { runId: run.runId },
              geometry: { type: 'Polygon', coordinates: [snap.uncertaintyPolygon] },
            });
          }
          snap.particles.forEach((p) => {
            particleFeatures.push({
              type: 'Feature',
              properties: { id: p.id, status: p.status },
              geometry: { type: 'Point', coordinates: p.coordinates },
            });
          });
        }
      });
    }

    (map.getSource('drift-traj-src') as maplibregl.GeoJSONSource)?.setData({
      type: 'FeatureCollection',
      features: trajFeatures,
    });
    (map.getSource('drift-particles-src') as maplibregl.GeoJSONSource)?.setData({
      type: 'FeatureCollection',
      features: particleFeatures,
    });
    (map.getSource('drift-uncertainty-src') as maplibregl.GeoJSONSource)?.setData({
      type: 'FeatureCollection',
      features: uncertaintyFeatures,
    });

    // Currents & Wind vectors with directional arrowheads
    const currentFeatures: GeoJsonFeature[] = layers.oceanCurrents
      ? currentVectors.flatMap((v) =>
          vectorWithArrowheadFeatures(v.id, v.coordinates, v.directionDeg, v.speedMs, 0.55)
        )
      : [];

    const windFeatures: GeoJsonFeature[] = layers.windVectors
      ? currentVectors.flatMap((v) =>
          vectorWithArrowheadFeatures(v.id, v.coordinates, v.windDirDeg, v.windSpeedMs, 0.045)
        )
      : [];

    (map.getSource('currents-src') as maplibregl.GeoJSONSource)?.setData({
      type: 'FeatureCollection',
      features: currentFeatures,
    });
    (map.getSource('wind-src') as maplibregl.GeoJSONSource)?.setData({
      type: 'FeatureCollection',
      features: windFeatures,
    });

    const candidateFeatures: GeoJsonFeature[] = candidatesVisible
      ? candidates.map((c) => ({
          type: 'Feature',
          properties: {
            candidate_id: c.candidate_id,
            selected: c.candidate_id === selectedCandidateId,
            mean_fdi_standard: c.mean_fdi_standard,
            estimated_area_m2: c.estimated_area_m2,
          },
          geometry: c.geometry as GeoJsonGeometry,
        }))
      : [];

    (map.getSource('floating-candidates-src') as maplibregl.GeoJSONSource)?.setData({
      type: 'FeatureCollection',
      features: candidateFeatures,
    });

    (map.getSource('coastal-aoi-src') as maplibregl.GeoJSONSource)?.setData({
      type: 'FeatureCollection',
      features: coastalAoiGeometry
        ? [{ type: 'Feature', properties: {}, geometry: coastalAoiGeometry }]
        : [],
    });

    (map.getSource('coastal-scene-footprint-src') as maplibregl.GeoJSONSource)?.setData({
      type: 'FeatureCollection',
      features: coastalSceneFootprint
        ? [{ type: 'Feature', properties: {}, geometry: coastalSceneFootprint }]
        : [],
    });

    if (map.getLayer('graticule-layer')) {
      map.setLayoutProperty(
        'graticule-layer',
        'visibility',
        layers.bathymetryGrid ? 'visible' : 'none'
      );
    }
  }, [
    mapReady,
    styleRevision,
    detections,
    hotspots,
    driftRuns,
    currentVectors,
    layers,
    forecastHour,
    selectedDetectionId,
    selectedHotspotId,
    isolatedDriftDetectionId,
    candidates,
    candidatesVisible,
    selectedCandidateId,
    coastalAoiGeometry,
    coastalSceneFootprint,
  ]);

  // Sync georeferenced Sentinel-2 spectral index overlay (NDVI / NDWI / FDI)
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady || !map.isStyleLoaded()) return;

    const srcId = 'spectral-index-src';
    const layerId = 'spectral-index-layer';

    if (!activeSpectralOverlay) {
      if (map.getLayer(layerId)) map.removeLayer(layerId);
      if (map.getSource(srcId)) map.removeSource(srcId);
      return;
    }

    const { left, bottom, right, top } = activeSpectralOverlay.wgs84Bounds;
    const coords: [[number, number], [number, number], [number, number], [number, number]] = [
      [left, top],
      [right, top],
      [right, bottom],
      [left, bottom],
    ];
    const apiOrigin = API_BASE_URL.replace(/\/api\/?$/, '');
    const imageUrl = activeSpectralOverlay.previewUrl.startsWith('http')
      ? activeSpectralOverlay.previewUrl
      : `${apiOrigin}${activeSpectralOverlay.previewUrl}`;

    const existingSource = map.getSource(srcId) as maplibregl.ImageSource | undefined;
    if (existingSource) {
      existingSource.updateImage({ url: imageUrl, coordinates: coords });
    } else {
      map.addSource(srcId, {
        type: 'image',
        url: imageUrl,
        coordinates: coords,
      });
      const beforeLayer = map.getLayer('detections-poly-fill') ? 'detections-poly-fill' : undefined;
      map.addLayer(
        {
          id: layerId,
          type: 'raster',
          source: srcId,
          paint: {
            'raster-opacity': 0.72,
            'raster-resampling': 'nearest',
          },
        },
        beforeLayer
      );
    }
  }, [mapReady, styleRevision, activeSpectralOverlay]);

  return (
    <div style={{ position: 'relative', width: '100%', height: '100%', minHeight: 400 }}>
      <div
        ref={containerRef}
        style={{ width: '100%', height: '100%', minHeight: 400, backgroundColor: '#040911' }}
      />

      {/* Top-center Map Loading / Tile Error / Spectral Indicator Status */}
      {(basemapLoading || isDataLoading || tileError || activeSpectralOverlay) && (
        <div
          style={{
            position: 'absolute',
            top: 14,
            left: '50%',
            transform: 'translateX(-50%)',
            zIndex: 24,
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            gap: 6,
          }}
        >
          {(basemapLoading || isDataLoading) && (
            <div
              className="mono"
              style={{
                background: 'var(--bg-panel)',
                backdropFilter: 'blur(12px)',
                border: '1px solid var(--border-medium)',
                borderRadius: 99,
                padding: '5px 12px',
                fontSize: 11,
                color: 'var(--accent-cyan)',
                display: 'flex',
                alignItems: 'center',
                gap: 7,
                boxShadow: 'var(--shadow-hud)',
              }}
            >
              <Loader2 size={12} className="cw-spin" />
              {basemapLoading ? 'Loading CARTO Dark Matter GL basemap…' : 'Syncing basin spatial layers…'}
            </div>
          )}
          {activeSpectralOverlay && (
            <div
              className="mono"
              style={{
                background: 'rgba(15, 23, 42, 0.92)',
                backdropFilter: 'blur(10px)',
                border: '1px solid rgba(45, 212, 191, 0.45)',
                borderRadius: 99,
                padding: '4px 10px',
                fontSize: 10,
                color: '#5eead4',
                display: 'flex',
                alignItems: 'center',
                gap: 8,
                boxShadow: 'var(--shadow-hud)',
              }}
            >
              <span>
                {activeSpectralOverlay.indexName} Spectral Indicator ·{' '}
                {activeSpectralOverlay.sceneIdentifier.slice(0, 24)}… (Not Confirmed Plastic)
              </span>
              {onClearSpectralOverlay && (
                <button
                  type="button"
                  onClick={onClearSpectralOverlay}
                  style={{
                    background: 'rgba(45, 212, 191, 0.16)',
                    border: '1px solid rgba(45, 212, 191, 0.35)',
                    color: '#ccfbf1',
                    borderRadius: 4,
                    padding: '1px 6px',
                    fontSize: 9.5,
                    cursor: 'pointer',
                  }}
                >
                  Hide
                </button>
              )}
            </div>
          )}
          {tileError && (
            <div
              className="mono"
              style={{
                background: 'rgba(15, 23, 42, 0.94)',
                border: '1px solid rgba(245, 158, 11, 0.45)',
                borderRadius: 8,
                padding: '5px 10px',
                fontSize: 10.5,
                color: '#fbbf24',
                display: 'flex',
                alignItems: 'center',
                gap: 8,
                boxShadow: 'var(--shadow-hud)',
              }}
            >
              <AlertTriangle size={12} />
              <span>{tileError}</span>
              <button
                onClick={() => {
                  setTileError(null);
                  setBasemapLoading(true);
                  usingFallbackStyleRef.current = false;
                  setMapRetryKey((k) => k + 1);
                }}
                style={{
                  background: 'rgba(245, 158, 11, 0.16)',
                  border: '1px solid rgba(245, 158, 11, 0.4)',
                  borderRadius: 4,
                  color: '#fde68a',
                  fontSize: 10,
                  padding: '2px 6px',
                  cursor: 'pointer',
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 3,
                }}
              >
                <RotateCcw size={10} /> Retry
              </button>
            </div>
          )}
        </div>
      )}

      {/* Bottom-left Coordinate & Legend HUD */}
      <div
        style={{
          position: 'absolute',
          bottom: 76,
          left: leftPanelCollapsed ? 14 : 328,
          zIndex: 15,
          display: 'flex',
          alignItems: 'center',
          gap: 10,
          pointerEvents: 'none',
          transition: 'left 160ms ease',
        }}
      >
        <div
          className="mono"
          style={{
            background: 'var(--bg-panel)',
            backdropFilter: 'blur(12px)',
            border: '1px solid var(--border-subtle)',
            borderRadius: 7,
            padding: '5px 10px',
            fontSize: 11,
            color: 'var(--text-secondary)',
            boxShadow: 'var(--shadow-hud)',
          }}
        >
          LAT {cursorCoords[1].toFixed(4)}° · LON {cursorCoords[0].toFixed(4)}° · Z{' '}
          {zoomLevel.toFixed(1)}
        </div>

        <div
          className="cw-map-legend"
          style={{
            background: 'var(--bg-panel)',
            backdropFilter: 'blur(12px)',
            border: '1px solid var(--border-subtle)',
            borderRadius: 7,
            padding: '5px 10px',
            fontSize: 10.5,
            color: 'var(--text-secondary)',
            display: 'flex',
            alignItems: 'center',
            gap: 10,
            boxShadow: 'var(--shadow-hud)',
          }}
        >
          <span style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
            <span style={{ width: 8, height: 8, borderRadius: '50%', background: '#ff5a36' }} />
            Plastic
          </span>
          <span style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
            <span style={{ width: 8, height: 8, borderRadius: '50%', background: '#22c55e' }} />
            Seaweed
          </span>
          <span style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
            <span style={{ width: 8, height: 8, borderRadius: '50%', background: '#38bdf8' }} />
            Foam / Float
          </span>
          <span style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
            <span style={{ width: 8, height: 8, borderRadius: '50%', background: '#ef4444' }} />
            P1 Stranding
          </span>
        </div>
      </div>
    </div>
  );
};
