import { useEffect, useMemo, useState } from 'react';
import { AlertCircle, CheckCircle2, RotateCcw, ShieldAlert, X } from 'lucide-react';
import { FORECAST_HOURS } from './utils/forecastConfig';
import type {
  ActiveSpectralOverlay,
  BasinId,
  ChatMessage,
  CoastalHotspot,
  DebrisClass,
  DetectionFeature,
  LayerVisibilityState,
  MapSyncAction,
  OperationalMode,
  VerificationStatus,
} from './types/coastwise';
import { copilotService } from './services/copilotService';
import type { CoastalAOIItem, CoastalSceneItem } from './types/coastal';
import type { FloatingCandidateSummary } from './types/scene';
import { USE_MOCK_DATA } from './services/apiClient';
import { useBasins } from './hooks/useBasins';
import { useBackendHealth, useDashboardSummary } from './hooks/useDashboardSummary';
import { useDetections } from './hooks/useDetections';
import { useDetectionDetails } from './hooks/useDetectionDetails';
import { useDriftRuns } from './hooks/useDriftRuns';
import { useMetoceanVectors } from './hooks/useMetoceanVectors';
import { useHotspots } from './hooks/useHotspots';
import { useScenes } from './hooks/useScenes';
import { CommandHeader } from './components/CommandHeader';
import { LayerAndFilterPanel } from './components/LayerAndFilterPanel';
import { MarineMapCanvas } from './components/MarineMapCanvas';
import { InspectorPanel } from './components/InspectorPanel';
import { CopilotDrawer } from './components/CopilotDrawer';
import { TimelineScrubber } from './components/TimelineScrubber';
import { CoastalRiskMatrix } from './components/CoastalRiskMatrix';

const FALLBACK_BASIN = {
  id: 'bay_of_bengal' as BasinId,
  name: 'Bay of Bengal (East Coast)',
  center: [82.4, 15.6] as [number, number],
  zoom: 5.8,
  activePass: 'Loading pass…',
  metOceanSummary: {
    currentKnots: 0,
    windKnots: 0,
    waveHeightM: 0,
    sstC: 0,
  },
};

export function App() {
  const [activeBasinId, setActiveBasinId] = useState<BasinId>('bay_of_bengal');
  const [mode, setMode] = useState<OperationalMode>('surveillance');
  const [forecastHour, setForecastHour] = useState<number>(0);
  const [isPlaying, setIsPlaying] = useState<boolean>(false);

  const [layers, setLayers] = useState<LayerVisibilityState>({
    sentinel2Optical: true,
    sentinel1Sar: true,
    openDriftPlumes: true,
    oceanCurrents: true,
    windVectors: false,
    coastalRiskZones: true,
    bathymetryGrid: true,
  });

  const [activeClasses, setActiveClasses] = useState<Record<DebrisClass, boolean>>({
    plastic: true,
    seaweed: true,
    foam: true,
    wave_glint: false,
  });
  const [minConfidence, setMinConfidence] = useState<number>(0.75);

  const [selectedDetectionId, setSelectedDetectionId] = useState<string | null>('DET-2026-0842');
  const [selectedHotspotId, setSelectedHotspotId] = useState<string | null>(null);
  const [flyToTarget, setFlyToTarget] = useState<{
    coordinates: [number, number];
    zoom?: number;
    ts: number;
  } | null>(null);

  const [copilotOpen, setCopilotOpen] = useState<boolean>(false);
  const [messages, setMessages] = useState<ChatMessage[]>(() =>
    copilotService.getInitialMessages()
  );
  const [copilotLoading, setCopilotLoading] = useState<boolean>(false);
  const [copilotError, setCopilotError] = useState<string | null>(null);
  const [lastCopilotPrompt, setLastCopilotPrompt] = useState<string | null>(null);

  const [riskMatrixOpen, setRiskMatrixOpen] = useState<boolean>(true);
  const [activeSpectralOverlay, setActiveSpectralOverlay] = useState<ActiveSpectralOverlay | null>(null);
  const [floatingCandidates, setFloatingCandidates] = useState<FloatingCandidateSummary[]>([]);
  const [candidatesVisible, setCandidatesVisible] = useState<boolean>(true);
  const [selectedCandidateId, setSelectedCandidateId] = useState<string | null>(null);
  const [selectedCoastalAoi, setSelectedCoastalAoi] = useState<CoastalAOIItem | null>(null);
  const [selectedCoastalScene, setSelectedCoastalScene] = useState<CoastalSceneItem | null>(null);
  const [viewportWidth, setViewportWidth] = useState<number>(() =>
    typeof window !== 'undefined' ? window.innerWidth : 1440
  );
  const [leftPanelCollapsed, setLeftPanelCollapsed] = useState<boolean>(() =>
    typeof window !== 'undefined' ? window.innerWidth <= 1024 : false
  );

  const [windageFactor, setWindageFactor] = useState<number>(0.015);
  const [stokesDriftEnabled, setStokesDriftEnabled] = useState<boolean>(true);
  const [isolatedDriftDetectionId, setIsolatedDriftDetectionId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [successNotice, setSuccessNotice] = useState<string | null>(null);

  useEffect(() => {
    if (!successNotice) return;
    const t = window.setTimeout(() => setSuccessNotice(null), 4500);
    return () => window.clearTimeout(t);
  }, [successNotice]);

  useEffect(() => {
    const onResize = () => setViewportWidth(window.innerWidth);
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, []);

  const handleSelectCandidate = (candidate: FloatingCandidateSummary) => {
    setSelectedCandidateId(candidate.candidate_id);
    setFlyToTarget({
      coordinates: candidate.representative_point,
      zoom: 12.5,
      ts: Date.now(),
    });
  };

  const handleSelectCoastalAoi = (aoi: CoastalAOIItem | null) => {
    setSelectedCoastalAoi(aoi);
    if (aoi) {
      const [minLon, minLat, maxLon, maxLat] = aoi.bbox;
      setFlyToTarget({
        coordinates: [(minLon + maxLon) / 2, (minLat + maxLat) / 2],
        zoom: 8.8,
        ts: Date.now(),
      });
    }
  };

  const handleSelectCoastalScene = (scene: CoastalSceneItem | null) => {
    setSelectedCoastalScene(scene);
    const ring = scene?.footprint_geojson?.coordinates?.[0];
    if (ring && ring.length > 0) {
      const lon = ring.reduce((acc, p) => acc + p[0], 0) / ring.length;
      const lat = ring.reduce((acc, p) => acc + p[1], 0) / ring.length;
      setFlyToTarget({
        coordinates: [lon, lat],
        zoom: 8.2,
        ts: Date.now(),
      });
    }
  };

  const isCompactDesktop = viewportWidth <= 1280;
  const isTabletOrMobile = viewportWidth <= 1024;

  // Data Hooks
  const enabledClassList = useMemo(
    () => (Object.keys(activeClasses) as DebrisClass[]).filter((c) => activeClasses[c]),
    [activeClasses]
  );

  const healthQuery = useBackendHealth();
  const summaryQuery = useDashboardSummary();
  const basinsQuery = useBasins();
  const detectionsQuery = useDetections({
    basin: activeBasinId,
    classes: enabledClassList,
    minConfidence,
  });
  const detectionDetailQuery = useDetectionDetails(selectedDetectionId);
  const driftRunsQuery = useDriftRuns({
    basin: activeBasinId,
    detectionId: isolatedDriftDetectionId ?? undefined,
  });
  const metoceanQuery = useMetoceanVectors({ basin: activeBasinId });
  const hotspotsQuery = useHotspots({ basin: activeBasinId });
  const scenesQuery = useScenes(activeBasinId);

  const basins = useMemo(
    () => (basinsQuery.data.length > 0 ? basinsQuery.data : [FALLBACK_BASIN]),
    [basinsQuery.data]
  );
  const activeBasin = useMemo(
    () => basins.find((b) => b.id === activeBasinId) ?? basins[0],
    [basins, activeBasinId]
  );

  const filteredDetections = detectionsQuery.data;
  const basinHotspots = hotspotsQuery.data;

  const selectedDetection = useMemo(
    () =>
      detectionDetailQuery.data ??
      filteredDetections.find((d) => d.id === selectedDetectionId) ??
      null,
    [detectionDetailQuery.data, filteredDetections, selectedDetectionId]
  );

  const selectedHotspot = useMemo(
    () => basinHotspots.find((h) => h.id === selectedHotspotId) ?? null,
    [basinHotspots, selectedHotspotId]
  );

  const isDataLoading =
    basinsQuery.isLoading ||
    detectionsQuery.isLoading ||
    driftRunsQuery.isLoading ||
    metoceanQuery.isLoading ||
    hotspotsQuery.isLoading;

  const dataError =
    actionError ||
    healthQuery.error ||
    summaryQuery.error ||
    basinsQuery.error ||
    detectionsQuery.error ||
    detectionDetailQuery.error ||
    driftRunsQuery.error ||
    metoceanQuery.error ||
    hotspotsQuery.error;

  const handleRetryAllData = () => {
    setActionError(null);
    healthQuery.refetch();
    summaryQuery.refetch();
    basinsQuery.refetch();
    detectionsQuery.refetch();
    detectionDetailQuery.refetch();
    driftRunsQuery.refetch();
    metoceanQuery.refetch();
    hotspotsQuery.refetch();
    scenesQuery.refetch();
  };

  const backendStatus: 'connected' | 'mock' | 'error' = USE_MOCK_DATA
    ? 'mock'
    : healthQuery.error || summaryQuery.error
      ? 'error'
      : 'connected';

  // Playback loop for OpenDrift timeline
  useEffect(() => {
    if (!isPlaying) return;
    const timer = window.setInterval(() => {
      setForecastHour((prev) => {
        const idx = FORECAST_HOURS.indexOf(prev as (typeof FORECAST_HOURS)[number]);
        const nextIdx = (idx + 1) % FORECAST_HOURS.length;
        return FORECAST_HOURS[nextIdx];
      });
    }, 1300);
    return () => window.clearInterval(timer);
  }, [isPlaying]);

  const handleSelectBasin = (id: BasinId) => {
    setActiveBasinId(id);
    setIsolatedDriftDetectionId(null);
    setSelectedDetectionId(null);
    setSelectedHotspotId(null);
  };

  const handleChangeMode = (nextMode: OperationalMode) => {
    setMode(nextMode);
    if (nextMode === 'drift') {
      setLayers((prev) => ({ ...prev, openDriftPlumes: true, oceanCurrents: true }));
      if (forecastHour === 0) setForecastHour(48);
    } else if (nextMode === 'coastal_risk') {
      setLayers((prev) => ({ ...prev, coastalRiskZones: true, openDriftPlumes: true }));
      setRiskMatrixOpen(true);
    }
  };

  const handleToggleLayer = (key: keyof LayerVisibilityState) => {
    setLayers((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  const handleToggleClass = (cls: DebrisClass) => {
    setActiveClasses((prev) => ({ ...prev, [cls]: !prev[cls] }));
  };

  const handleResetFilters = () => {
    setActiveClasses({
      plastic: true,
      seaweed: true,
      foam: true,
      wave_glint: false,
    });
    setMinConfidence(0.75);
    setLayers((prev) => ({ ...prev, sentinel2Optical: true, sentinel1Sar: true }));
  };

  const handleSelectDetection = (det: DetectionFeature) => {
    setSelectedDetectionId(det.id);
    setSelectedHotspotId(null);
    if (isCompactDesktop) setCopilotOpen(false);
    setFlyToTarget({ coordinates: det.coordinates, zoom: 8.4, ts: Date.now() });
  };

  const handleSelectHotspot = (hs: CoastalHotspot) => {
    setSelectedHotspotId(hs.id);
    setSelectedDetectionId(null);
    if (isCompactDesktop) setCopilotOpen(false);
    setFlyToTarget({ coordinates: hs.coordinates, zoom: 9.0, ts: Date.now() });
  };

  const handleDiscoverScenes = async () => {
    setActionError(null);
    try {
      const res = await scenesQuery.discover({
        basin_id: activeBasinId,
        max_cloud_cover: 30,
        limit: 15,
      });
      setSuccessNotice(
        `CDSE STAC (${activeBasin.id}): discovered ${res.discovered_count} Sentinel-2 L2A scenes (${res.inserted_count} new, ${res.skipped_count} existing).`
      );
    } catch (err: unknown) {
      setActionError(
        err instanceof Error ? err.message : 'Failed to discover Sentinel-2 scenes.'
      );
    }
  };

  const handleUpdateHotspotStatus = async (hotspotId: string, status: VerificationStatus) => {
    setActionError(null);
    try {
      const updated = await hotspotsQuery.updateStatus(hotspotId, status);
      setSuccessNotice(`Hotspot ${updated.id} status updated to "${updated.verificationStatus}".`);
    } catch (err: unknown) {
      setActionError(
        err instanceof Error ? err.message : 'Failed to update coastal hotspot status.'
      );
    }
  };

  const handleTriggerDriftSimulation = async (
    detectionId: string,
    windage = windageFactor,
    stokes = stokesDriftEnabled
  ) => {
    setActionError(null);
    try {
      const created = await driftRunsQuery.runSimulation({
        detectionId,
        windageFactor: windage,
        stokesDriftEnabled: stokes,
      });
      setSuccessNotice(
        `OpenDrift run ${created.runId} queued (pending execution, windage ${(created.windageFactor * 100).toFixed(1)}%).`
      );
    } catch (err: unknown) {
      setActionError(
        err instanceof Error ? err.message : 'Failed to execute OpenDrift simulation.'
      );
    }
  };

  const handleSendCopilotMessage = async (text: string) => {
    const nowUtc = new Date().toISOString().slice(11, 16) + ' UTC';
    const userMsg: ChatMessage = {
      id: `user-${Date.now()}`,
      role: 'user',
      timestamp: nowUtc,
      content: text,
    };
    setMessages((prev) => [...prev, userMsg]);
    setLastCopilotPrompt(text);
    setCopilotError(null);
    setCopilotLoading(true);
    if (isCompactDesktop) {
      setSelectedDetectionId(null);
      setSelectedHotspotId(null);
    }
    setCopilotOpen(true);

    try {
      const response = await copilotService.queryCopilot({
        query: text,
        basinId: activeBasinId,
        forecastHour,
        selectedDetectionId,
        selectedHotspotId,
      });
      setMessages((prev) => [...prev, response.message]);
    } catch (err: unknown) {
      setCopilotError(
        err instanceof Error ? err.message : 'Failed to query AI Analyst endpoint.'
      );
    } finally {
      setCopilotLoading(false);
    }
  };

  const handleExecuteAction = (action: MapSyncAction) => {
    if (action.type === 'fly_to_detection' && action.targetId) {
      setSelectedDetectionId(action.targetId);
      setSelectedHotspotId(null);
      const det = filteredDetections.find((d) => d.id === action.targetId);
      if (det) {
        setActiveBasinId(det.basin);
        handleSelectDetection(det);
      }
    } else if (action.type === 'fly_to_hotspot' && action.targetId) {
      const hs = basinHotspots.find((h) => h.id === action.targetId);
      if (hs) {
        setActiveBasinId(hs.basin);
        handleSelectHotspot(hs);
      }
    } else if (action.type === 'set_forecast_hour' && action.forecastHour !== undefined) {
      setForecastHour(action.forecastHour);
      setMode('drift');
      setLayers((prev) => ({ ...prev, openDriftPlumes: true }));
    } else if (action.type === 'switch_mode' && action.mode) {
      handleChangeMode(action.mode);
    }
  };

  const plasticCount = filteredDetections.filter((d) => d.classification === 'plastic').length;
  const criticalHotspotCount = basinHotspots.filter((h) => h.priority === 'P1').length;
  const hasInspectorOpen = Boolean(selectedDetection || selectedHotspot);
  const matrixLeftOffset = isTabletOrMobile ? 12 : leftPanelCollapsed ? 104 : 328;
  const matrixRightOffset = isTabletOrMobile
    ? 12
    : copilotOpen && hasInspectorOpen && !isCompactDesktop
      ? 756
      : hasInspectorOpen || copilotOpen
        ? 372
        : 12;

  return (
    <div style={{ width: '100vw', height: '100vh', display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
      <CommandHeader
        basins={basins}
        activeBasin={activeBasin}
        onSelectBasin={handleSelectBasin}
        mode={mode}
        onChangeMode={handleChangeMode}
        copilotOpen={copilotOpen}
        onToggleCopilot={() => {
          setCopilotOpen((o) => {
            const next = !o;
            if (next && isCompactDesktop) {
              setSelectedDetectionId(null);
              setSelectedHotspotId(null);
            }
            return next;
          });
        }}
        plasticCount={plasticCount}
        criticalHotspotCount={criticalHotspotCount}
        forecastHour={forecastHour}
        backendStatus={backendStatus}
        syntheticDetectionsCount={summaryQuery.data?.synthetic_detections}
        realDetectionsCount={summaryQuery.data?.real_detections}
      />

      <main style={{ position: 'relative', flex: 1, overflow: 'hidden' }}>
        <MarineMapCanvas
          activeBasin={activeBasin}
          detections={filteredDetections}
          hotspots={basinHotspots}
          driftRuns={driftRunsQuery.data}
          currentVectors={metoceanQuery.data}
          layers={layers}
          forecastHour={forecastHour}
          selectedDetectionId={selectedDetectionId}
          selectedHotspotId={selectedHotspotId}
          flyToTarget={flyToTarget}
          onSelectDetection={handleSelectDetection}
          onSelectHotspot={handleSelectHotspot}
          leftPanelCollapsed={leftPanelCollapsed || isTabletOrMobile}
          isDataLoading={isDataLoading}
          isolatedDriftDetectionId={isolatedDriftDetectionId}
          activeSpectralOverlay={activeSpectralOverlay}
          onClearSpectralOverlay={() => setActiveSpectralOverlay(null)}
          candidates={floatingCandidates}
          candidatesVisible={candidatesVisible}
          selectedCandidateId={selectedCandidateId}
          onSelectCandidate={handleSelectCandidate}
          coastalAoiGeometry={selectedCoastalAoi?.geojson_geometry ?? null}
          coastalSceneFootprint={selectedCoastalScene?.footprint_geojson ?? null}
        />

        {/* FastAPI / Data Error Banner (no silent fallback) */}
        {dataError && (
          <div
            role="alert"
            className="mono"
            style={{
              position: 'absolute',
              top: 52,
              left: '50%',
              transform: 'translateX(-50%)',
              zIndex: 28,
              background: 'rgba(28, 12, 16, 0.94)',
              border: '1px solid rgba(239, 68, 68, 0.55)',
              borderRadius: 8,
              padding: '7px 12px',
              fontSize: 11,
              color: '#fca5a5',
              display: 'flex',
              alignItems: 'center',
              gap: 10,
              boxShadow: 'var(--shadow-hud)',
              maxWidth: '90vw',
            }}
          >
            <AlertCircle size={14} color="#ef4444" />
            <span>
              [{USE_MOCK_DATA ? 'MOCK' : 'API'}] {dataError}
            </span>
            <button
              onClick={handleRetryAllData}
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 4,
                padding: '3px 8px',
                borderRadius: 5,
                border: '1px solid rgba(239, 68, 68, 0.5)',
                background: 'rgba(239, 68, 68, 0.2)',
                color: '#fecaca',
                fontSize: 10.5,
                fontWeight: 600,
                cursor: 'pointer',
              }}
            >
              <RotateCcw size={11} />
              Retry
            </button>
          </div>
        )}

        {successNotice && (
          <div
            role="status"
            className="mono"
            style={{
              position: 'absolute',
              top: dataError ? 96 : 52,
              left: '50%',
              transform: 'translateX(-50%)',
              zIndex: 28,
              background: 'rgba(8, 28, 30, 0.94)',
              border: '1px solid rgba(45, 212, 191, 0.5)',
              borderRadius: 8,
              padding: '7px 12px',
              fontSize: 11,
              color: '#5eead4',
              display: 'flex',
              alignItems: 'center',
              gap: 9,
              boxShadow: 'var(--shadow-hud)',
              maxWidth: '90vw',
            }}
          >
            <CheckCircle2 size={14} color="#2dd4bf" />
            <span>{successNotice}</span>
            <button
              onClick={() => setSuccessNotice(null)}
              aria-label="Dismiss notification"
              style={{
                background: 'transparent',
                border: 'none',
                color: '#5eead4',
                cursor: 'pointer',
                padding: 0,
                display: 'inline-flex',
              }}
            >
              <X size={12} />
            </button>
          </div>
        )}

        <LayerAndFilterPanel
          layers={layers}
          onToggleLayer={handleToggleLayer}
          activeClasses={activeClasses}
          onToggleClass={handleToggleClass}
          minConfidence={minConfidence}
          onChangeMinConfidence={setMinConfidence}
          detections={filteredDetections}
          hotspots={basinHotspots}
          selectedDetectionId={selectedDetectionId}
          selectedHotspotId={selectedHotspotId}
          onSelectDetection={handleSelectDetection}
          onSelectHotspot={handleSelectHotspot}
          onResetFilters={handleResetFilters}
          collapsed={leftPanelCollapsed}
          onToggleCollapsed={setLeftPanelCollapsed}
          scenes={scenesQuery.data}
          activeBasinName={activeBasin.name}
          scenesLoading={scenesQuery.isLoading}
          scenesDiscovering={scenesQuery.isDiscovering}
          scenesError={scenesQuery.error}
          onDiscoverScenes={() => {
            void handleDiscoverScenes();
          }}
          onRetryScenes={scenesQuery.refetch}
          activeSpectralOverlay={activeSpectralOverlay}
          onSelectSpectralOverlay={setActiveSpectralOverlay}
          candidatesVisible={candidatesVisible}
          onToggleCandidatesVisible={() => setCandidatesVisible((v) => !v)}
          selectedCandidateId={selectedCandidateId}
          onSelectCandidate={handleSelectCandidate}
          onCandidatesUpdated={setFloatingCandidates}
          onSelectCoastalAoi={handleSelectCoastalAoi}
          onSelectCoastalScene={handleSelectCoastalScene}
        />

        {mode === 'coastal_risk' && riskMatrixOpen && (
          <CoastalRiskMatrix
            hotspots={basinHotspots}
            selectedHotspotId={selectedHotspotId}
            onSelectHotspot={handleSelectHotspot}
            onClose={() => setRiskMatrixOpen(false)}
            leftOffsetPx={matrixLeftOffset}
            rightOffsetPx={matrixRightOffset}
          />
        )}

        {mode === 'coastal_risk' && !riskMatrixOpen && (
          <button
            onClick={() => setRiskMatrixOpen(true)}
            style={{
              position: 'absolute',
              top: 14,
              left: matrixLeftOffset,
              zIndex: 18,
              background: 'var(--bg-panel)',
              backdropFilter: 'blur(12px)',
              border: '1px solid rgba(239, 68, 68, 0.45)',
              borderRadius: 8,
              color: 'var(--text-primary)',
              padding: '7px 12px',
              display: 'inline-flex',
              alignItems: 'center',
              gap: 7,
              cursor: 'pointer',
              boxShadow: 'var(--shadow-hud)',
              fontSize: 12,
              fontWeight: 600,
            }}
          >
            <ShieldAlert size={14} color="#ef4444" />
            Reopen Priority Matrix
          </button>
        )}

        <InspectorPanel
          detection={selectedDetection}
          hotspot={selectedHotspot}
          onClose={() => {
            setSelectedDetectionId(null);
            setSelectedHotspotId(null);
          }}
          onSimulateDrift={(detId) => {
            setSelectedDetectionId(detId);
            setIsolatedDriftDetectionId(detId);
            setMode('drift');
            setLayers((prev) => ({ ...prev, openDriftPlumes: true, oceanCurrents: true }));
            setForecastHour(48);
            void handleTriggerDriftSimulation(detId);
          }}
          onAskCopilot={(prompt) => {
            void handleSendCopilotMessage(prompt);
          }}
          onUpdateHotspotStatus={(hsId, status) => {
            void handleUpdateHotspotStatus(hsId, status);
          }}
          onSelectDetectionById={(detId) => {
            setSelectedDetectionId(detId);
            setSelectedHotspotId(null);
            const det = filteredDetections.find((d) => d.id === detId);
            if (det) handleSelectDetection(det);
          }}
        />

        <CopilotDrawer
          open={copilotOpen}
          onClose={() => setCopilotOpen(false)}
          messages={messages}
          onSendMessage={(text) => {
            void handleSendCopilotMessage(text);
          }}
          onExecuteAction={handleExecuteAction}
          activeBasin={activeBasin}
          selectedDetection={selectedDetection}
          selectedHotspot={selectedHotspot}
          forecastHour={forecastHour}
          hasInspectorOpen={!isCompactDesktop && hasInspectorOpen}
          isLoading={copilotLoading}
          error={copilotError}
          onRetry={
            lastCopilotPrompt
              ? () => {
                  void handleSendCopilotMessage(lastCopilotPrompt);
                }
              : undefined
          }
        />

        <TimelineScrubber
          forecastHour={forecastHour}
          onChangeForecastHour={(hr) => {
            setIsPlaying(false);
            setForecastHour(hr);
          }}
          isPlaying={isPlaying}
          onTogglePlay={() => setIsPlaying((p) => !p)}
          windageFactor={windageFactor}
          onChangeWindage={(val) => {
            setWindageFactor(val);
            if (selectedDetectionId) {
              void handleTriggerDriftSimulation(selectedDetectionId, val, stokesDriftEnabled);
            }
          }}
          stokesDriftEnabled={stokesDriftEnabled}
          onToggleStokes={() => {
            const next = !stokesDriftEnabled;
            setStokesDriftEnabled(next);
            if (selectedDetectionId) {
              void handleTriggerDriftSimulation(selectedDetectionId, windageFactor, next);
            }
          }}
          isSimulatingDrift={driftRunsQuery.isSimulating}
          isolatedDetectionId={isolatedDriftDetectionId}
          onClearIsolation={() => setIsolatedDriftDetectionId(null)}
        />
      </main>
    </div>
  );
}

export default App;
