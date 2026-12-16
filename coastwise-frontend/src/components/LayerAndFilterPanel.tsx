import React, { useState } from 'react';
import {
  AlertCircle,
  ChevronLeft,
  ChevronRight,
  Cloud,
  Download,
  Eye,
  EyeOff,
  Filter,
  Layers,
  Loader2,
  MapPin,
  Radar,
  RotateCcw,
  Satellite,
  ShieldAlert,
} from 'lucide-react';
import type {
  ActiveSpectralOverlay,
  CoastalHotspot,
  DebrisClass,
  DetectionFeature,
  LayerVisibilityState,
  RasterInspectionResponse,
  SatelliteSceneItem,
  SceneAlignmentResponse,
  SceneAssetsResponse,
  SceneCloudMaskResponse,
  SceneConfoundersResponse,
  SceneIndicesResponse,
  SceneStandardIndicesResponse,
  SceneWaterMaskResponse,
} from '../types/coastwise';
import { sceneService } from '../services/sceneService';
import type { CoastalAOIItem, CoastalSceneItem } from '../types/coastal';
import type { FloatingCandidateSummary, SceneCandidatesResponse } from '../types/scene';
import { CoastalDiscoverySection } from './CoastalDiscoverySection';
import { BenchmarkModelSection } from './BenchmarkModelSection';
import { CLASS_META, PRIORITY_META, formatCoords } from '../utils/classificationMeta';

interface LayerAndFilterPanelProps {
  layers: LayerVisibilityState;
  onToggleLayer: (key: keyof LayerVisibilityState) => void;
  activeClasses: Record<DebrisClass, boolean>;
  onToggleClass: (cls: DebrisClass) => void;
  minConfidence: number;
  onChangeMinConfidence: (val: number) => void;
  detections: DetectionFeature[];
  hotspots: CoastalHotspot[];
  selectedDetectionId: string | null;
  selectedHotspotId: string | null;
  onSelectDetection: (det: DetectionFeature) => void;
  onSelectHotspot: (hs: CoastalHotspot) => void;
  onResetFilters?: () => void;
  collapsed?: boolean;
  onToggleCollapsed?: (collapsed: boolean) => void;
  scenes?: SatelliteSceneItem[];
  activeBasinName?: string;
  scenesLoading?: boolean;
  scenesDiscovering?: boolean;
  scenesError?: string | null;
  onDiscoverScenes?: () => void;
  onRetryScenes?: () => void;
  activeSpectralOverlay?: ActiveSpectralOverlay | null;
  onSelectSpectralOverlay?: (overlay: ActiveSpectralOverlay | null) => void;
  candidatesVisible?: boolean;
  onToggleCandidatesVisible?: () => void;
  selectedCandidateId?: string | null;
  onSelectCandidate?: (candidate: FloatingCandidateSummary) => void;
  onCandidatesUpdated?: (candidates: FloatingCandidateSummary[]) => void;
  onSelectCoastalAoi?: (aoi: CoastalAOIItem | null) => void;
  onSelectCoastalScene?: (scene: CoastalSceneItem | null) => void;
}

export const LayerAndFilterPanel: React.FC<LayerAndFilterPanelProps> = ({
  layers,
  onToggleLayer,
  activeClasses,
  onToggleClass,
  minConfidence,
  onChangeMinConfidence,
  detections,
  hotspots,
  selectedDetectionId,
  selectedHotspotId,
  onSelectDetection,
  onSelectHotspot,
  onResetFilters,
  collapsed: controlledCollapsed,
  onToggleCollapsed,
  scenes = [],
  activeBasinName = '',
  scenesLoading = false,
  scenesDiscovering = false,
  scenesError = null,
  onDiscoverScenes,
  onRetryScenes,
  activeSpectralOverlay = null,
  onSelectSpectralOverlay,
  candidatesVisible = true,
  onToggleCandidatesVisible,
  selectedCandidateId = null,
  onSelectCandidate,
  onCandidatesUpdated,
  onSelectCoastalAoi,
  onSelectCoastalScene,
}) => {
  const [internalCollapsed, setInternalCollapsed] = useState(false);
  const collapsed = controlledCollapsed ?? internalCollapsed;
  const setCollapsed = (next: boolean) => {
    setInternalCollapsed(next);
    onToggleCollapsed?.(next);
  };
  const [queueTab, setQueueTab] = useState<'detections' | 'hotspots' | 'scenes'>('detections');
  const [expandedSceneId, setExpandedSceneId] = useState<string | null>(null);
  const [sceneAssetsMap, setSceneAssetsMap] = useState<Record<string, SceneAssetsResponse>>({});
  const [sceneAssetsLoading, setSceneAssetsLoading] = useState<Record<string, boolean>>({});
  const [sceneAssetsError, setSceneAssetsError] = useState<Record<string, string | null>>({});
  const [assetDownloading, setAssetDownloading] = useState<Record<string, boolean>>({});
  const [assetDownloadError, setAssetDownloadError] = useState<Record<string, string | null>>({});
  const [assetInspection, setAssetInspection] = useState<Record<string, RasterInspectionResponse>>({});
  const [assetInspectLoading, setAssetInspectLoading] = useState<Record<string, boolean>>({});
  const [assetInspectError, setAssetInspectError] = useState<Record<string, string | null>>({});
  const [sceneIndicesMap, setSceneIndicesMap] = useState<Record<string, SceneIndicesResponse>>({});
  const [indicesProcessing, setIndicesProcessing] = useState<Record<string, boolean>>({});
  const [indicesError, setIndicesError] = useState<Record<string, string | null>>({});
  const [cloudMaskMap, setCloudMaskMap] = useState<Record<string, SceneCloudMaskResponse>>({});
  const [cloudMaskProcessing, setCloudMaskProcessing] = useState<Record<string, boolean>>({});
  const [cloudMaskError, setCloudMaskError] = useState<Record<string, string | null>>({});
  const [alignmentMap, setAlignmentMap] = useState<Record<string, SceneAlignmentResponse>>({});
  const [alignmentProcessing, setAlignmentProcessing] = useState<Record<string, boolean>>({});
  const [alignmentError, setAlignmentError] = useState<Record<string, string | null>>({});
  const [standardIndicesMap, setStandardIndicesMap] = useState<
    Record<string, SceneStandardIndicesResponse>
  >({});
  const [standardIndicesProcessing, setStandardIndicesProcessing] = useState<
    Record<string, boolean>
  >({});
  const [standardIndicesError, setStandardIndicesError] = useState<Record<string, string | null>>(
    {}
  );
  const [waterMaskMap, setWaterMaskMap] = useState<Record<string, SceneWaterMaskResponse>>({});
  const [waterMaskProcessing, setWaterMaskProcessing] = useState<Record<string, boolean>>({});
  const [waterMaskError, setWaterMaskError] = useState<Record<string, string | null>>({});
  const [confoundersMap, setConfoundersMap] = useState<Record<string, SceneConfoundersResponse>>({});
  const [confoundersProcessing, setConfoundersProcessing] = useState<Record<string, boolean>>({});
  const [confoundersError, setConfoundersError] = useState<Record<string, string | null>>({});
  const [candidatesMap, setCandidatesMap] = useState<Record<string, SceneCandidatesResponse>>({});
  const [candidatesProcessing, setCandidatesProcessing] = useState<Record<string, boolean>>({});
  const [candidatesError, setCandidatesError] = useState<Record<string, string | null>>({});

  const DOWNLOADABLE_BANDS = new Set(['B02', 'B03', 'B04', 'B06', 'B08', 'B11', 'SCL']);

  const handleDownloadAsset = async (
    sceneIdentifier: string,
    band: string,
    assetKey: string
  ) => {
    const key = `${sceneIdentifier}:${band}`;
    setAssetDownloading((prev) => ({ ...prev, [key]: true }));
    setAssetDownloadError((prev) => ({ ...prev, [key]: null }));
    try {
      await sceneService.downloadAsset(sceneIdentifier, assetKey);
      await loadSceneAssets(sceneIdentifier);
      onRetryScenes?.();
    } catch (err: unknown) {
      setAssetDownloadError((prev) => ({
        ...prev,
        [key]:
          err instanceof Error ? err.message : `${band} raster download failed.`,
      }));
      try {
        await loadSceneAssets(sceneIdentifier);
      } catch {
        // Keep the primary download error visible even if asset refresh fails.
      }
    } finally {
      setAssetDownloading((prev) => ({ ...prev, [key]: false }));
    }
  };

  const handleInspectAsset = async (
    sceneIdentifier: string,
    band: string,
    assetKey: string
  ) => {
    const key = `${sceneIdentifier}:${band}`;
    setAssetInspectLoading((prev) => ({ ...prev, [key]: true }));
    setAssetInspectError((prev) => ({ ...prev, [key]: null }));
    try {
      const inspected = await sceneService.inspectSceneAsset(sceneIdentifier, assetKey);
      setAssetInspection((prev) => ({ ...prev, [key]: inspected }));
    } catch (err: unknown) {
      setAssetInspectError((prev) => ({
        ...prev,
        [key]:
          err instanceof Error ? err.message : `${band} raster inspection failed.`,
      }));
    } finally {
      setAssetInspectLoading((prev) => ({ ...prev, [key]: false }));
    }
  };

  const handleProcessIndices = async (sceneIdentifier: string) => {
    setIndicesProcessing((prev) => ({ ...prev, [sceneIdentifier]: true }));
    setIndicesError((prev) => ({ ...prev, [sceneIdentifier]: null }));
    try {
      const res = await sceneService.processSceneIndices(sceneIdentifier);
      setSceneIndicesMap((prev) => ({ ...prev, [sceneIdentifier]: res }));
    } catch (err: unknown) {
      setIndicesError((prev) => ({
        ...prev,
        [sceneIdentifier]:
          err instanceof Error ? err.message : 'Spectral index processing failed.',
      }));
    } finally {
      setIndicesProcessing((prev) => ({ ...prev, [sceneIdentifier]: false }));
    }
  };

  const handleProcessAlignment = async (sceneIdentifier: string) => {
    if (alignmentProcessing[sceneIdentifier]) return;
    setAlignmentProcessing((prev) => ({ ...prev, [sceneIdentifier]: true }));
    setAlignmentError((prev) => ({ ...prev, [sceneIdentifier]: null }));
    try {
      const res = await sceneService.processAlignment(sceneIdentifier);
      setAlignmentMap((prev) => ({ ...prev, [sceneIdentifier]: res }));
    } catch (err: unknown) {
      setAlignmentError((prev) => ({
        ...prev,
        [sceneIdentifier]:
          err instanceof Error ? err.message : 'B06/B11 raster alignment failed.',
      }));
    } finally {
      setAlignmentProcessing((prev) => ({ ...prev, [sceneIdentifier]: false }));
    }
  };

  const handleProcessStandardIndices = async (sceneIdentifier: string) => {
    if (standardIndicesProcessing[sceneIdentifier]) return;
    setStandardIndicesProcessing((prev) => ({ ...prev, [sceneIdentifier]: true }));
    setStandardIndicesError((prev) => ({ ...prev, [sceneIdentifier]: null }));
    try {
      const res = await sceneService.processStandardIndices(sceneIdentifier);
      setStandardIndicesMap((prev) => ({ ...prev, [sceneIdentifier]: res }));
    } catch (err: unknown) {
      setStandardIndicesError((prev) => ({
        ...prev,
        [sceneIdentifier]:
          err instanceof Error ? err.message : 'Standard FDI & NDMI processing failed.',
      }));
    } finally {
      setStandardIndicesProcessing((prev) => ({ ...prev, [sceneIdentifier]: false }));
    }
  };

  const handleProcessWaterMask = async (sceneIdentifier: string) => {
    if (waterMaskProcessing[sceneIdentifier]) return;
    setWaterMaskProcessing((prev) => ({ ...prev, [sceneIdentifier]: true }));
    setWaterMaskError((prev) => ({ ...prev, [sceneIdentifier]: null }));
    try {
      const res = await sceneService.processWaterMask(sceneIdentifier);
      setWaterMaskMap((prev) => ({ ...prev, [sceneIdentifier]: res }));
    } catch (err: unknown) {
      setWaterMaskError((prev) => ({
        ...prev,
        [sceneIdentifier]:
          err instanceof Error ? err.message : 'SCL water masking failed.',
      }));
    } finally {
      setWaterMaskProcessing((prev) => ({ ...prev, [sceneIdentifier]: false }));
    }
  };

  const handleProcessConfounders = async (sceneIdentifier: string) => {
    if (confoundersProcessing[sceneIdentifier]) return;
    setConfoundersProcessing((prev) => ({ ...prev, [sceneIdentifier]: true }));
    setConfoundersError((prev) => ({ ...prev, [sceneIdentifier]: null }));
    try {
      const res = await sceneService.processConfounders(sceneIdentifier);
      setConfoundersMap((prev) => ({ ...prev, [sceneIdentifier]: res }));
    } catch (err: unknown) {
      setConfoundersError((prev) => ({
        ...prev,
        [sceneIdentifier]:
          err instanceof Error ? err.message : 'Spectral confounder analysis failed.',
      }));
    } finally {
      setConfoundersProcessing((prev) => ({ ...prev, [sceneIdentifier]: false }));
    }
  };

  const handleProcessCandidates = async (sceneIdentifier: string) => {
    if (candidatesProcessing[sceneIdentifier]) return;
    setCandidatesProcessing((prev) => ({ ...prev, [sceneIdentifier]: true }));
    setCandidatesError((prev) => ({ ...prev, [sceneIdentifier]: null }));
    try {
      const res = await sceneService.processCandidates(sceneIdentifier, {});
      setCandidatesMap((prev) => ({ ...prev, [sceneIdentifier]: res }));
      onCandidatesUpdated?.(res.candidates);
    } catch (err: unknown) {
      setCandidatesError((prev) => ({
        ...prev,
        [sceneIdentifier]:
          err instanceof Error ? err.message : 'Floating material candidate extraction failed.',
      }));
    } finally {
      setCandidatesProcessing((prev) => ({ ...prev, [sceneIdentifier]: false }));
    }
  };

  const handleProcessCloudMask = async (sceneIdentifier: string) => {
    setCloudMaskProcessing((prev) => ({ ...prev, [sceneIdentifier]: true }));
    setCloudMaskError((prev) => ({ ...prev, [sceneIdentifier]: null }));
    try {
      const res = await sceneService.processCloudMask(sceneIdentifier);
      setCloudMaskMap((prev) => ({ ...prev, [sceneIdentifier]: res }));
    } catch (err: unknown) {
      setCloudMaskError((prev) => ({
        ...prev,
        [sceneIdentifier]:
          err instanceof Error ? err.message : 'SCL cloud masking failed.',
      }));
    } finally {
      setCloudMaskProcessing((prev) => ({ ...prev, [sceneIdentifier]: false }));
    }
  };

  const loadSceneAssets = async (sceneIdentifier: string) => {
    setSceneAssetsLoading((prev) => ({ ...prev, [sceneIdentifier]: true }));
    setSceneAssetsError((prev) => ({ ...prev, [sceneIdentifier]: null }));
    try {
      const res = await sceneService.getSceneAssets(sceneIdentifier);
      setSceneAssetsMap((prev) => ({ ...prev, [sceneIdentifier]: res }));
      try {
        const idxRes = await sceneService.getSceneIndices(sceneIdentifier);
        setSceneIndicesMap((prev) => ({ ...prev, [sceneIdentifier]: idxRes }));
      } catch {
        // Optional spectral index status fetch; ignore if unavailable.
      }
      try {
        const cmRes = await sceneService.getCloudMask(sceneIdentifier);
        setCloudMaskMap((prev) => ({ ...prev, [sceneIdentifier]: cmRes }));
      } catch {
        // Optional cloud-mask status fetch; ignore if unavailable.
      }
      try {
        const alRes = await sceneService.getAlignment(sceneIdentifier);
        setAlignmentMap((prev) => ({ ...prev, [sceneIdentifier]: alRes }));
      } catch {
        // Optional alignment status fetch; ignore if unavailable.
      }
      try {
        const stdRes = await sceneService.getStandardIndices(sceneIdentifier);
        setStandardIndicesMap((prev) => ({ ...prev, [sceneIdentifier]: stdRes }));
      } catch {
        // Optional standard spectral status fetch; ignore if unavailable.
      }
      try {
        const wmRes = await sceneService.getWaterMask(sceneIdentifier);
        setWaterMaskMap((prev) => ({ ...prev, [sceneIdentifier]: wmRes }));
      } catch {
        // Optional water-mask status fetch; ignore if unavailable.
      }
      try {
        const confRes = await sceneService.getConfounders(sceneIdentifier);
        setConfoundersMap((prev) => ({ ...prev, [sceneIdentifier]: confRes }));
      } catch {
        // Optional confounder analysis status fetch; ignore if unavailable.
      }
      try {
        const candRes = await sceneService.getCandidates(sceneIdentifier);
        setCandidatesMap((prev) => ({ ...prev, [sceneIdentifier]: candRes }));
        if (Array.isArray(candRes.candidates) && candRes.candidates.length > 0) {
          onCandidatesUpdated?.(candRes.candidates);
        }
      } catch {
        // Optional floating material candidate status fetch; ignore if unavailable.
      }
    } catch (err: unknown) {
      setSceneAssetsError((prev) => ({
        ...prev,
        [sceneIdentifier]:
          err instanceof Error ? err.message : 'Failed to inspect scene assets.',
      }));
    } finally {
      setSceneAssetsLoading((prev) => ({ ...prev, [sceneIdentifier]: false }));
    }
  };

  const handleToggleSceneAssets = (sceneIdentifier: string) => {
    if (expandedSceneId === sceneIdentifier) {
      setExpandedSceneId(null);
      return;
    }
    setExpandedSceneId(sceneIdentifier);
    if (!sceneAssetsMap[sceneIdentifier] && !sceneAssetsLoading[sceneIdentifier]) {
      void loadSceneAssets(sceneIdentifier);
    }
  };

  if (collapsed) {
    return (
      <button
        onClick={() => setCollapsed(false)}
        title="Expand Layers & Detections Dock"
        style={{
          position: 'absolute',
          top: 14,
          left: 14,
          zIndex: 20,
          background: 'var(--bg-panel)',
          backdropFilter: 'blur(12px)',
          border: '1px solid var(--border-medium)',
          borderRadius: 8,
          color: 'var(--text-primary)',
          padding: '8px 10px',
          display: 'flex',
          alignItems: 'center',
          gap: 6,
          cursor: 'pointer',
          boxShadow: 'var(--shadow-hud)',
          fontSize: 12,
          fontWeight: 600,
        }}
      >
        <Layers size={15} color="var(--accent-cyan)" />
        Layers
        <ChevronRight size={14} />
      </button>
    );
  }

  const layerItems: { key: keyof LayerVisibilityState; label: string; source: string }[] = [
    { key: 'sentinel2Optical', label: 'Sentinel-2 MSI Detections', source: 'Optical 10m' },
    { key: 'sentinel1Sar', label: 'Sentinel-1 SAR Targets', source: 'C-Band VV/VH' },
    { key: 'openDriftPlumes', label: 'OpenDrift Plumes & Tracks', source: 'PlastDrift' },
    { key: 'oceanCurrents', label: 'Ocean Surface Currents', source: 'CMEMS / INCOIS' },
    { key: 'windVectors', label: '10m Wind Field', source: 'ERA5' },
    { key: 'coastalRiskZones', label: 'Coastal Risk Corridors', source: 'Stranding' },
    { key: 'bathymetryGrid', label: 'Lat/Lon Graticule Grid', source: 'Reference' },
  ];

  return (
    <aside
      className="cw-left-dock"
      style={{
        position: 'absolute',
        top: 12,
        left: 12,
        bottom: 76,
        zIndex: 20,
        background: 'var(--bg-panel)',
        backdropFilter: 'blur(16px)',
        border: '1px solid var(--border-subtle)',
        borderRadius: 'var(--radius-lg)',
        boxShadow: 'var(--shadow-hud)',
        display: 'flex',
        flexDirection: 'column',
        overflow: 'hidden',
      }}
    >
      {/* Header */}
      <div
        style={{
          padding: '10px 12px',
          borderBottom: '1px solid var(--border-subtle)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 7 }}>
          <Radar size={15} color="var(--accent-cyan)" />
          <span style={{ fontSize: 12, fontWeight: 600, letterSpacing: '0.04em' }}>
            LAYERS &amp; TARGETS
          </span>
        </div>
        <button
          onClick={() => setCollapsed(true)}
          title="Collapse panel"
          style={{
            background: 'transparent',
            border: 'none',
            color: 'var(--text-secondary)',
            cursor: 'pointer',
            padding: 2,
          }}
        >
          <ChevronLeft size={16} />
        </button>
      </div>

      <div style={{ overflowY: 'auto', flex: 1, padding: '10px 12px', display: 'flex', flexDirection: 'column', gap: 14 }}>
        {/* Data Layers */}
        <section>
          <div
            style={{
              fontSize: 10.5,
              fontWeight: 600,
              color: 'var(--text-muted)',
              textTransform: 'uppercase',
              letterSpacing: '0.06em',
              marginBottom: 7,
              display: 'flex',
              alignItems: 'center',
              gap: 5,
            }}
          >
            <Layers size={12} /> Sensor &amp; Met-Ocean Layers
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
            {layerItems.map((item) => {
              const active = layers[item.key];
              return (
                <button
                  key={item.key}
                  onClick={() => onToggleLayer(item.key)}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    padding: '6px 8px',
                    borderRadius: 6,
                    border: active ? '1px solid var(--border-medium)' : '1px solid transparent',
                    background: active ? 'rgba(56, 189, 248, 0.08)' : 'rgba(14, 27, 46, 0.45)',
                    color: active ? 'var(--text-primary)' : 'var(--text-muted)',
                    cursor: 'pointer',
                    textAlign: 'left',
                    fontSize: 11.5,
                  }}
                >
                  <div style={{ display: 'flex', flexDirection: 'column' }}>
                    <span style={{ fontWeight: 500 }}>{item.label}</span>
                    <span className="mono" style={{ fontSize: 9.5, color: 'var(--text-muted)' }}>
                      {item.source}
                    </span>
                  </div>
                  {active ? (
                    <Eye size={13} color="var(--accent-cyan)" />
                  ) : (
                    <EyeOff size={13} color="var(--text-muted)" />
                  )}
                </button>
              );
            })}
          </div>
        </section>

        {/* AI Classification Filter */}
        <section>
          <div
            style={{
              fontSize: 10.5,
              fontWeight: 600,
              color: 'var(--text-muted)',
              textTransform: 'uppercase',
              letterSpacing: '0.06em',
              marginBottom: 7,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
            }}
          >
            <span style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
              <Filter size={12} /> AI Class Disambiguation
            </span>
            <span className="mono" style={{ color: 'var(--accent-cyan)' }}>
              ≥ {Math.round(minConfidence * 100)}%
            </span>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 5, marginBottom: 8 }}>
            {(Object.keys(CLASS_META) as DebrisClass[]).map((cls) => {
              const meta = CLASS_META[cls];
              const enabled = activeClasses[cls];
              return (
                <button
                  key={cls}
                  onClick={() => onToggleClass(cls)}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 6,
                    padding: '5px 7px',
                    borderRadius: 6,
                    border: enabled
                      ? `1px solid ${meta.color}66`
                      : '1px solid var(--border-subtle)',
                    background: enabled ? meta.bg : 'transparent',
                    color: enabled ? 'var(--text-primary)' : 'var(--text-muted)',
                    fontSize: 11,
                    fontWeight: 500,
                    cursor: 'pointer',
                  }}
                >
                  <span
                    style={{
                      width: 8,
                      height: 8,
                      borderRadius: '50%',
                      background: meta.color,
                      opacity: enabled ? 1 : 0.35,
                      flexShrink: 0,
                    }}
                  />
                  <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {meta.shortLabel}
                  </span>
                </button>
              );
            })}
          </div>

          <input
            aria-label="Minimum Confidence Threshold"
            type="range"
            min={0.5}
            max={0.95}
            step={0.01}
            value={minConfidence}
            onChange={(e) => onChangeMinConfidence(parseFloat(e.target.value))}
            style={{ width: '100%', accentColor: '#38bdf8', cursor: 'pointer' }}
          />
        </section>

        {/* Synced Detections / Hotspots Queue */}
        <section style={{ display: 'flex', flexDirection: 'column', gap: 7 }}>
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: '1fr 1fr 1fr',
              background: 'rgba(11, 22, 39, 0.85)',
              borderRadius: 7,
              padding: 2,
              border: '1px solid var(--border-subtle)',
            }}
          >
            <button
              onClick={() => setQueueTab('detections')}
              style={{
                padding: '5px 4px',
                borderRadius: 5,
                border: 'none',
                fontSize: 10.5,
                fontWeight: 600,
                cursor: 'pointer',
                background: queueTab === 'detections' ? 'rgba(56,189,248,0.18)' : 'transparent',
                color: queueTab === 'detections' ? 'var(--accent-cyan)' : 'var(--text-secondary)',
              }}
            >
              Targets ({detections.length})
            </button>
            <button
              onClick={() => setQueueTab('hotspots')}
              style={{
                padding: '5px 4px',
                borderRadius: 5,
                border: 'none',
                fontSize: 10.5,
                fontWeight: 600,
                cursor: 'pointer',
                background: queueTab === 'hotspots' ? 'rgba(239,68,68,0.18)' : 'transparent',
                color: queueTab === 'hotspots' ? '#f87171' : 'var(--text-secondary)',
              }}
            >
              Risks ({hotspots.length})
            </button>
            <button
              onClick={() => setQueueTab('scenes')}
              style={{
                padding: '5px 4px',
                borderRadius: 5,
                border: 'none',
                fontSize: 10.5,
                fontWeight: 600,
                cursor: 'pointer',
                background: queueTab === 'scenes' ? 'rgba(20,184,166,0.18)' : 'transparent',
                color: queueTab === 'scenes' ? '#2dd4bf' : 'var(--text-secondary)',
              }}
            >
              Scenes ({scenes.length})
            </button>
          </div>

          {queueTab === 'detections' ? (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
              {detections.length === 0 ? (
                <div
                  style={{
                    padding: '18px 12px',
                    borderRadius: 8,
                    border: '1px dashed var(--border-medium)',
                    background: 'rgba(14, 27, 46, 0.45)',
                    textAlign: 'center',
                    display: 'flex',
                    flexDirection: 'column',
                    alignItems: 'center',
                    gap: 8,
                  }}
                >
                  <div style={{ fontSize: 12, fontWeight: 600, color: 'var(--text-primary)' }}>
                    No matching detections
                  </div>
                  <div style={{ fontSize: 11, color: 'var(--text-muted)', lineHeight: 1.4 }}>
                    Adjust AI class filters or lower the confidence threshold to view targets.
                  </div>
                  {onResetFilters && (
                    <button
                      onClick={onResetFilters}
                      style={{
                        display: 'inline-flex',
                        alignItems: 'center',
                        gap: 5,
                        padding: '5px 10px',
                        borderRadius: 6,
                        border: '1px solid rgba(56, 189, 248, 0.45)',
                        background: 'rgba(56, 189, 248, 0.14)',
                        color: 'var(--accent-cyan)',
                        fontSize: 11,
                        fontWeight: 600,
                        cursor: 'pointer',
                      }}
                    >
                      <RotateCcw size={11} />
                      Reset Filters
                    </button>
                  )}
                </div>
              ) : (
                detections.map((det) => {
                const meta = CLASS_META[det.classification];
                const selected = det.id === selectedDetectionId;
                return (
                  <button
                    key={det.id}
                    onClick={() => onSelectDetection(det)}
                    style={{
                      textAlign: 'left',
                      padding: '8px 9px',
                      borderRadius: 8,
                      border: selected
                        ? `1px solid ${meta.color}`
                        : '1px solid var(--border-subtle)',
                      background: selected ? 'rgba(22, 42, 70, 0.95)' : 'rgba(14, 27, 46, 0.55)',
                      cursor: 'pointer',
                      display: 'flex',
                      flexDirection: 'column',
                      gap: 4,
                    }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                      <span className="mono" style={{ fontSize: 10, color: 'var(--text-muted)' }}>
                        {det.id}
                      </span>
                      <span
                        className="mono"
                        style={{
                          fontSize: 10,
                          padding: '1px 6px',
                          borderRadius: 4,
                          color: meta.color,
                          background: meta.bg,
                          fontWeight: 600,
                        }}
                      >
                        {meta.shortLabel} · {Math.round(det.confidence * 100)}%
                      </span>
                    </div>
                    <div style={{ fontSize: 12, fontWeight: 600, color: 'var(--text-primary)' }}>
                      {det.name}
                    </div>
                    <div
                      className="mono"
                      style={{
                        display: 'flex',
                        justifyContent: 'space-between',
                        fontSize: 10,
                        color: 'var(--text-secondary)',
                      }}
                    >
                      <span style={{ display: 'flex', alignItems: 'center', gap: 3 }}>
                        <MapPin size={10} /> {formatCoords(det.coordinates)}
                      </span>
                      <span>{det.sensor === 'Multi-Sensor Fusion' ? 'S1+S2' : det.sensor.split(' ')[0]}</span>
                    </div>
                  </button>
                );
              })
              )}
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
              {hotspots.length === 0 ? (
                <div
                  style={{
                    padding: '18px 12px',
                    borderRadius: 8,
                    border: '1px dashed var(--border-medium)',
                    background: 'rgba(14, 27, 46, 0.45)',
                    textAlign: 'center',
                    fontSize: 11.5,
                    color: 'var(--text-muted)',
                  }}
                >
                  No coastal hotspots flagged in this basin.
                </div>
              ) : (
                hotspots.map((hs) => {
                const pMeta = PRIORITY_META[hs.priority];
                const selected = hs.id === selectedHotspotId;
                return (
                  <button
                    key={hs.id}
                    onClick={() => onSelectHotspot(hs)}
                    style={{
                      textAlign: 'left',
                      padding: '8px 9px',
                      borderRadius: 8,
                      border: selected
                        ? `1px solid ${pMeta.color}`
                        : '1px solid var(--border-subtle)',
                      background: selected ? 'rgba(22, 42, 70, 0.95)' : 'rgba(14, 27, 46, 0.55)',
                      cursor: 'pointer',
                      display: 'flex',
                      flexDirection: 'column',
                      gap: 4,
                    }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                      <span
                        className="mono"
                        style={{
                          fontSize: 9.5,
                          padding: '1px 6px',
                          borderRadius: 4,
                          color: pMeta.color,
                          background: pMeta.bg,
                          fontWeight: 700,
                        }}
                      >
                        {pMeta.label}
                      </span>
                      <span className="mono" style={{ fontSize: 10, color: 'var(--text-secondary)' }}>
                        Stranding {Math.round(hs.strandingProbability * 100)}%
                      </span>
                    </div>
                    <div style={{ fontSize: 12, fontWeight: 600, color: 'var(--text-primary)' }}>
                      {hs.sectorName}
                    </div>
                    <div
                      className="mono"
                      style={{
                        display: 'flex',
                        justifyContent: 'space-between',
                        fontSize: 10,
                        color: 'var(--text-muted)',
                      }}
                    >
                      <span style={{ display: 'flex', alignItems: 'center', gap: 3 }}>
                        <ShieldAlert size={10} /> ETA {hs.predictedArrivalWindow}
                      </span>
                      <span>{hs.estimatedLoadKgPerKm} kg/km</span>
                    </div>
                  </button>
                );
              })
              )}
            </div>
          )}

          {queueTab === 'scenes' && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 7 }}>
              <CoastalDiscoverySection
                onSelectCoastalAoi={onSelectCoastalAoi}
                onSelectCoastalScene={onSelectCoastalScene}
                onSceneAcquired={onRetryScenes}
              />
              <BenchmarkModelSection
                activeSpectralOverlay={activeSpectralOverlay}
                onSelectSpectralOverlay={onSelectSpectralOverlay}
              />
              {onDiscoverScenes && (
                <button
                  onClick={onDiscoverScenes}
                  disabled={scenesDiscovering}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    gap: 6,
                    padding: '7px 10px',
                    borderRadius: 7,
                    border: '1px solid rgba(45, 212, 191, 0.45)',
                    background: 'rgba(20, 184, 166, 0.16)',
                    color: '#2dd4bf',
                    fontSize: 11.5,
                    fontWeight: 600,
                    cursor: scenesDiscovering ? 'wait' : 'pointer',
                  }}
                >
                  {scenesDiscovering ? (
                    <Loader2 size={13} className="cw-spin" />
                  ) : (
                    <Satellite size={13} />
                  )}
                  {scenesDiscovering
                    ? 'Querying Copernicus STAC…'
                    : 'Discover S2 L2A Scenes'}
                </button>
              )}

              {scenesError && (
                <div
                  style={{
                    padding: '8px 10px',
                    borderRadius: 7,
                    border: '1px solid rgba(239, 68, 68, 0.4)',
                    background: 'rgba(239, 68, 68, 0.1)',
                    fontSize: 11,
                    color: '#fca5a5',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: 6,
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
                    <AlertCircle size={12} color="#ef4444" />
                    <span>{scenesError}</span>
                  </div>
                  {onRetryScenes && (
                    <button
                      onClick={onRetryScenes}
                      style={{
                        alignSelf: 'flex-start',
                        display: 'inline-flex',
                        alignItems: 'center',
                        gap: 4,
                        padding: '3px 8px',
                        borderRadius: 5,
                        border: '1px solid rgba(239, 68, 68, 0.45)',
                        background: 'rgba(239, 68, 68, 0.18)',
                        color: '#fecaca',
                        fontSize: 10.5,
                        cursor: 'pointer',
                      }}
                    >
                      <RotateCcw size={10} /> Retry
                    </button>
                  )}
                </div>
              )}

              {scenesLoading ? (
                <div
                  className="mono"
                  style={{
                    padding: '16px 10px',
                    textAlign: 'center',
                    fontSize: 11,
                    color: 'var(--accent-cyan)',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    gap: 6,
                  }}
                >
                  <Loader2 size={13} className="cw-spin" />
                  Loading satellite scenes…
                </div>
              ) : scenes.length === 0 ? (
                <div
                  style={{
                    padding: '16px 12px',
                    borderRadius: 8,
                    border: '1px dashed var(--border-medium)',
                    background: 'rgba(14, 27, 46, 0.45)',
                    textAlign: 'center',
                    fontSize: 11,
                    color: 'var(--text-muted)',
                    lineHeight: 1.45,
                  }}
                >
                  No Sentinel scenes ingested for {activeBasinName || 'this basin'}. Click{' '}
                  <strong>Discover S2 L2A Scenes</strong> to query Copernicus Data Space STAC.
                </div>
              ) : (
                scenes.map((sc) => {
                  const isExpanded = expandedSceneId === sc.scene_identifier;
                  const assetsData = sceneAssetsMap[sc.scene_identifier];
                  const assetsLoading = Boolean(sceneAssetsLoading[sc.scene_identifier]);
                  const assetsErr = sceneAssetsError[sc.scene_identifier];
                  return (
                    <div
                      key={sc.id}
                      style={{
                        padding: '8px 9px',
                        borderRadius: 8,
                        border: isExpanded
                          ? '1px solid rgba(45, 212, 191, 0.45)'
                          : '1px solid var(--border-subtle)',
                        background: 'rgba(14, 27, 46, 0.55)',
                        display: 'flex',
                        flexDirection: 'column',
                        gap: 4,
                      }}
                    >
                      <div
                        className="mono"
                        style={{
                          display: 'flex',
                          justifyContent: 'space-between',
                          alignItems: 'center',
                          fontSize: 9.8,
                        }}
                      >
                        <span style={{ color: '#2dd4bf', fontWeight: 600 }}>
                          {sc.platform} · {sc.processing_level}
                        </span>
                        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 3, color: 'var(--text-secondary)' }}>
                          <Cloud size={10} />
                          {sc.cloud_cover_pct !== null ? `${sc.cloud_cover_pct.toFixed(1)}%` : 'N/A'}
                        </span>
                      </div>
                      <div
                        className="mono"
                        style={{
                          fontSize: 10.2,
                          fontWeight: 600,
                          color: 'var(--text-primary)',
                          wordBreak: 'break-all',
                        }}
                      >
                        {sc.scene_identifier}
                      </div>
                      <div
                        className="mono"
                        style={{
                          display: 'flex',
                          justifyContent: 'space-between',
                          fontSize: 9.5,
                          color: 'var(--text-muted)',
                        }}
                      >
                        <span>{sc.acquired_at_utc.slice(0, 16).replace('T', ' ')} UTC</span>
                        <span style={{ color: sc.imagery_downloaded ? '#2dd4bf' : '#fbbf24' }}>
                          {sc.imagery_downloaded ? 'Imagery Ready' : 'Metadata Only'}
                        </span>
                      </div>
                      <div
                        style={{
                          display: 'flex',
                          justifyContent: 'space-between',
                          alignItems: 'center',
                          gap: 6,
                          marginTop: 2,
                        }}
                      >
                        <span style={{ fontSize: 9.5, color: 'var(--text-secondary)' }}>
                          {sc.provider} · {activeBasinName || 'Basin'}
                        </span>
                        <button
                          onClick={() => handleToggleSceneAssets(sc.scene_identifier)}
                          className="mono"
                          style={{
                            padding: '2px 7px',
                            borderRadius: 4,
                            border: '1px solid var(--border-medium)',
                            background: isExpanded
                              ? 'rgba(45, 212, 191, 0.16)'
                              : 'rgba(11, 22, 39, 0.8)',
                            color: isExpanded ? '#2dd4bf' : 'var(--accent-cyan)',
                            fontSize: 9.5,
                            fontWeight: 600,
                            cursor: 'pointer',
                            flexShrink: 0,
                          }}
                        >
                          {isExpanded ? 'Hide Assets' : 'Inspect Assets'}
                        </button>
                      </div>

                      {isExpanded && (
                        <div
                          style={{
                            marginTop: 6,
                            paddingTop: 6,
                            borderTop: '1px solid var(--border-subtle)',
                            display: 'flex',
                            flexDirection: 'column',
                            gap: 5,
                          }}
                        >
                          {assetsLoading ? (
                            <div
                              className="mono"
                              style={{
                                fontSize: 10,
                                color: 'var(--accent-cyan)',
                                display: 'flex',
                                alignItems: 'center',
                                gap: 5,
                              }}
                            >
                              <Loader2 size={11} className="cw-spin" />
                              Validating STAC band assets…
                            </div>
                          ) : assetsErr ? (
                            <div
                              style={{
                                fontSize: 10,
                                color: '#fca5a5',
                                display: 'flex',
                                flexDirection: 'column',
                                gap: 4,
                              }}
                            >
                              <span>{assetsErr}</span>
                              <button
                                onClick={() => {
                                  void loadSceneAssets(sc.scene_identifier);
                                }}
                                style={{
                                  alignSelf: 'flex-start',
                                  display: 'inline-flex',
                                  alignItems: 'center',
                                  gap: 4,
                                  padding: '2px 7px',
                                  borderRadius: 4,
                                  border: '1px solid rgba(239,68,68,0.45)',
                                  background: 'rgba(239,68,68,0.16)',
                                  color: '#fecaca',
                                  fontSize: 9.5,
                                  cursor: 'pointer',
                                }}
                              >
                                <RotateCcw size={9} /> Retry
                              </button>
                            </div>
                          ) : !assetsData || assetsData.assets.length === 0 ? (
                            <div style={{ fontSize: 10, color: 'var(--text-muted)' }}>
                              No STAC asset metadata available for this scene.
                            </div>
                          ) : (
                            <>
                              <div
                                className="mono"
                                style={{
                                  display: 'flex',
                                  justifyContent: 'space-between',
                                  fontSize: 9.5,
                                  color: 'var(--text-secondary)',
                                }}
                              >
                                <span>
                                  Status:{' '}
                                  <strong
                                    style={{
                                      color:
                                        assetsData.validation_status === 'valid'
                                          ? '#2dd4bf'
                                          : assetsData.validation_status === 'partial'
                                            ? '#fbbf24'
                                            : '#f87171',
                                    }}
                                  >
                                    {assetsData.validation_status.toUpperCase()}
                                  </strong>{' '}
                                  ({assetsData.available_count}/{assetsData.assets.length})
                                </span>
                                <span style={{ color: '#fbbf24' }}>
                                  {assetsData.imagery_downloaded ? 'Downloaded' : 'Metadata Only'}
                                </span>
                              </div>
                              <div style={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
                                {assetsData.assets.map((asset) => {
                                  const statusColor =
                                    asset.status === 'available'
                                      ? '#2dd4bf'
                                      : asset.status === 'missing'
                                        ? '#94a9c9'
                                        : '#f87171';
                                  const isDownloadable =
                                    DOWNLOADABLE_BANDS.has(asset.band) &&
                                    asset.status === 'available' &&
                                    Boolean(asset.asset_key);
                                  const assetStateKey = `${sc.scene_identifier}:${asset.band}`;
                                  const isDownloadingAsset = Boolean(assetDownloading[assetStateKey]);
                                  const dlErr =
                                    assetDownloadError[assetStateKey] || asset.download_error || null;
                                  const dlStatus = isDownloadingAsset
                                    ? 'downloading'
                                    : dlErr
                                      ? 'failed'
                                      : asset.download_status ?? 'not_downloaded';
                                  const isInspecting = Boolean(assetInspectLoading[assetStateKey]);
                                  const inspectResult = assetInspection[assetStateKey] ?? null;
                                  const inspectErr = assetInspectError[assetStateKey] ?? null;
                                  return (
                                    <div
                                      key={asset.band}
                                      style={{
                                        display: 'flex',
                                        flexDirection: 'column',
                                        gap: 4,
                                        padding: '4px 6px',
                                        borderRadius: 4,
                                        background: 'rgba(4, 9, 17, 0.55)',
                                      }}
                                    >
                                      <div
                                        className="mono"
                                        title={asset.validation_message ?? undefined}
                                        style={{
                                          display: 'flex',
                                          justifyContent: 'space-between',
                                          alignItems: 'center',
                                          fontSize: 9.5,
                                        }}
                                      >
                                        <span style={{ fontWeight: 600, color: 'var(--text-primary)' }}>
                                          {asset.band}
                                          {asset.resolution_m
                                            ? ` · native ${asset.resolution_m}m`
                                            : ''}
                                        </span>
                                        <span style={{ color: 'var(--text-muted)' }}>
                                          {asset.media_type ? asset.media_type.split(';')[0] : '—'}
                                        </span>
                                        <span style={{ color: statusColor, fontWeight: 600 }}>
                                          {asset.status}
                                        </span>
                                      </div>

                                      {isDownloadable && (
                                        <div
                                          className="mono"
                                          style={{
                                            display: 'flex',
                                            justifyContent: 'space-between',
                                            alignItems: 'center',
                                            gap: 6,
                                            paddingTop: 3,
                                            borderTop: '1px solid rgba(56, 189, 248, 0.1)',
                                            fontSize: 9.2,
                                          }}
                                        >
                                          <span
                                            style={{
                                              color:
                                                dlStatus === 'completed'
                                                  ? '#2dd4bf'
                                                  : dlStatus === 'failed'
                                                    ? '#f87171'
                                                    : dlStatus === 'downloading'
                                                      ? 'var(--accent-cyan)'
                                                      : 'var(--text-muted)',
                                            }}
                                          >
                                            {dlStatus === 'completed'
                                              ? `Download completed${asset.file_size_bytes ? ` (${(asset.file_size_bytes / (1024 * 1024)).toFixed(1)} MB)` : ''}`
                                              : dlStatus === 'downloading'
                                                ? 'Downloading…'
                                                : dlStatus === 'failed'
                                                  ? 'Download failed'
                                                  : 'Not downloaded'}
                                          </span>
                                          {dlStatus !== 'completed' ? (
                                            <button
                                              type="button"
                                              disabled={isDownloadingAsset}
                                              onClick={(e) => {
                                                e.stopPropagation();
                                                if (asset.asset_key) {
                                                  void handleDownloadAsset(
                                                    sc.scene_identifier,
                                                    asset.band,
                                                    asset.asset_key
                                                  );
                                                }
                                              }}
                                              style={{
                                                display: 'inline-flex',
                                                alignItems: 'center',
                                                gap: 4,
                                                padding: '2px 7px',
                                                borderRadius: 4,
                                                border:
                                                  dlStatus === 'failed'
                                                    ? '1px solid rgba(239, 68, 68, 0.5)'
                                                    : '1px solid rgba(56, 189, 248, 0.45)',
                                                background:
                                                  dlStatus === 'failed'
                                                    ? 'rgba(239, 68, 68, 0.16)'
                                                    : 'rgba(56, 189, 248, 0.14)',
                                                color:
                                                  dlStatus === 'failed'
                                                    ? '#fecaca'
                                                    : 'var(--accent-cyan)',
                                                fontSize: 9.2,
                                                fontWeight: 600,
                                                cursor: isDownloadingAsset ? 'wait' : 'pointer',
                                              }}
                                            >
                                              {isDownloadingAsset ? (
                                                <Loader2 size={9} className="cw-spin" />
                                              ) : dlStatus === 'failed' ? (
                                                <RotateCcw size={9} />
                                              ) : (
                                                <Download size={9} />
                                              )}
                                              {dlStatus === 'failed' ? 'Retry' : `Download ${asset.band}`}
                                            </button>
                                          ) : (
                                            <button
                                              type="button"
                                              disabled={isInspecting}
                                              onClick={(e) => {
                                                e.stopPropagation();
                                                if (asset.asset_key) {
                                                  void handleInspectAsset(
                                                    sc.scene_identifier,
                                                    asset.band,
                                                    asset.asset_key
                                                  );
                                                }
                                              }}
                                              style={{
                                                display: 'inline-flex',
                                                alignItems: 'center',
                                                gap: 4,
                                                padding: '2px 7px',
                                                borderRadius: 4,
                                                border: '1px solid rgba(45, 212, 191, 0.45)',
                                                background: 'rgba(45, 212, 191, 0.12)',
                                                color: '#5eead4',
                                                fontSize: 9.2,
                                                fontWeight: 600,
                                                cursor: isInspecting ? 'wait' : 'pointer',
                                              }}
                                            >
                                              {isInspecting ? (
                                                <Loader2 size={9} className="cw-spin" />
                                              ) : (
                                                <Eye size={9} />
                                              )}
                                              {isInspecting ? 'Inspecting…' : 'Inspect'}
                                            </button>
                                          )}
                                        </div>
                                      )}

                                      {isDownloadable && dlStatus === 'failed' && dlErr && (
                                        <div style={{ fontSize: 9, color: '#fca5a5', lineHeight: 1.3 }}>
                                          {dlErr}
                                        </div>
                                      )}

                                      {isDownloadable && inspectErr && (
                                        <div style={{ fontSize: 9, color: '#fca5a5', lineHeight: 1.3 }}>
                                          {inspectErr}
                                        </div>
                                      )}

                                      {isDownloadable && inspectResult && (
                                        <div
                                          className="mono"
                                          style={{
                                            fontSize: 8.8,
                                            color: 'var(--text-secondary)',
                                            background: 'rgba(15, 23, 42, 0.7)',
                                            border: '1px solid rgba(45, 212, 191, 0.2)',
                                            borderRadius: 4,
                                            padding: '4px 6px',
                                            display: 'flex',
                                            flexDirection: 'column',
                                            gap: 2,
                                          }}
                                        >
                                          <div>
                                            {inspectResult.crs ?? '—'} · {inspectResult.width}×{inspectResult.height} ·{' '}
                                            {inspectResult.dtype}
                                          </div>
                                          {inspectResult.statistics && (
                                            <div>
                                              Valid {inspectResult.statistics.valid_pixel_pct.toFixed(1)}% · Mean{' '}
                                              {inspectResult.statistics.mean.toFixed(1)} ({inspectResult.statistics.min.toFixed(0)}–
                                              {inspectResult.statistics.max.toFixed(0)})
                                            </div>
                                          )}
                                        </div>
                                      )}
                                    </div>
                                  );
                                })}
                              </div>

                              {/* Spectral Index Processing (NDVI / NDWI / FDI) */}
                              {(() => {
                                const allFourDownloaded = ['B02', 'B03', 'B04', 'B08'].every((b) =>
                                  assetsData.assets.some(
                                    (a) => a.band === b && a.download_status === 'completed'
                                  )
                                );
                                const idxData = sceneIndicesMap[sc.scene_identifier];
                                const isProc = Boolean(indicesProcessing[sc.scene_identifier]);
                                const procErr =
                                  indicesError[sc.scene_identifier] || idxData?.error_message || null;
                                const procStatus = isProc
                                  ? 'processing'
                                  : procErr
                                    ? 'failed'
                                    : idxData?.status ?? 'not_processed';

                                return (
                                  <div
                                    style={{
                                      marginTop: 4,
                                      padding: '6px 7px',
                                      borderRadius: 5,
                                      background: 'rgba(4, 9, 17, 0.65)',
                                      border: '1px solid rgba(56, 189, 248, 0.16)',
                                      display: 'flex',
                                      flexDirection: 'column',
                                      gap: 5,
                                    }}
                                  >
                                    <div
                                      className="mono"
                                      style={{
                                        display: 'flex',
                                        justifyContent: 'space-between',
                                        alignItems: 'center',
                                        gap: 6,
                                        fontSize: 9.2,
                                      }}
                                    >
                                      <span style={{ color: 'var(--text-primary)', fontWeight: 600 }}>
                                        Spectral Indices
                                      </span>
                                      <button
                                        type="button"
                                        disabled={!allFourDownloaded || isProc}
                                        onClick={(e) => {
                                          e.stopPropagation();
                                          void handleProcessIndices(sc.scene_identifier);
                                        }}
                                        style={{
                                          display: 'inline-flex',
                                          alignItems: 'center',
                                          gap: 4,
                                          padding: '2px 7px',
                                          borderRadius: 4,
                                          border: '1px solid rgba(56, 189, 248, 0.4)',
                                          background: allFourDownloaded
                                            ? 'rgba(56, 189, 248, 0.14)'
                                            : 'rgba(148, 163, 184, 0.08)',
                                          color: allFourDownloaded
                                            ? 'var(--accent-cyan)'
                                            : 'var(--text-muted)',
                                          fontSize: 9,
                                          fontWeight: 600,
                                          cursor:
                                            !allFourDownloaded || isProc ? 'not-allowed' : 'pointer',
                                        }}
                                      >
                                        {isProc && <Loader2 size={9} className="cw-spin" />}
                                        {isProc
                                          ? 'Processing…'
                                          : procStatus === 'completed'
                                            ? 'Recompute'
                                            : 'Compute Indices'}
                                      </button>
                                    </div>

                                    {!allFourDownloaded && (
                                      <div style={{ fontSize: 8.8, color: 'var(--text-muted)' }}>
                                        Download B02, B03, B04, and B08 to compute NDVI, NDWI, and FDI.
                                      </div>
                                    )}

                                    {procErr && (
                                      <div style={{ fontSize: 9, color: '#fca5a5', lineHeight: 1.3 }}>
                                        {procErr}
                                      </div>
                                    )}

                                    {procStatus === 'completed' && idxData && idxData.indices.length > 0 && (
                                      <>
                                        <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
                                          {idxData.indices.map((art) => {
                                            const isActive =
                                              activeSpectralOverlay?.sceneIdentifier === sc.scene_identifier &&
                                              activeSpectralOverlay?.indexName === art.index_name;
                                            return (
                                              <button
                                                key={art.index_name}
                                                type="button"
                                                onClick={(e) => {
                                                  e.stopPropagation();
                                                  if (!onSelectSpectralOverlay) return;
                                                  if (isActive) {
                                                    onSelectSpectralOverlay(null);
                                                  } else {
                                                    onSelectSpectralOverlay({
                                                      sceneIdentifier: sc.scene_identifier,
                                                      indexName: art.index_name,
                                                      previewUrl: art.preview_url,
                                                      wgs84Bounds: art.wgs84_bounds,
                                                      formula: art.formula,
                                                      scientificNote: art.scientific_note,
                                                      statistics: art.statistics,
                                                    });
                                                  }
                                                }}
                                                className="mono"
                                                style={{
                                                  padding: '2px 7px',
                                                  borderRadius: 4,
                                                  fontSize: 9,
                                                  fontWeight: 600,
                                                  cursor: 'pointer',
                                                  border: isActive
                                                    ? '1px solid rgba(45, 212, 191, 0.7)'
                                                    : '1px solid rgba(148, 163, 184, 0.28)',
                                                  background: isActive
                                                    ? 'rgba(45, 212, 191, 0.2)'
                                                    : 'rgba(15, 23, 42, 0.7)',
                                                  color: isActive ? '#5eead4' : 'var(--text-secondary)',
                                                }}
                                                title={art.scientific_note}
                                              >
                                                {art.index_name}
                                              </button>
                                            );
                                          })}
                                        </div>
                                        <div style={{ fontSize: 8.5, color: 'var(--text-muted)', lineHeight: 1.3 }}>
                                          Spectral indicators only — FDI highlights floating-material anomalies, not confirmed plastic.
                                        </div>
                                      </>
                                    )}
                                  </div>
                                );
                              })()}

                              {/* SCL Cloud Masking & Spectral Quality Control */}
                              {(() => {
                                const sclDownloaded = assetsData.assets.some(
                                  (a) => a.band === 'SCL' && a.download_status === 'completed'
                                );
                                const indicesReady =
                                  sceneIndicesMap[sc.scene_identifier]?.status === 'completed';
                                const canMask = sclDownloaded && indicesReady;
                                const cmData = cloudMaskMap[sc.scene_identifier];
                                const isMasking = Boolean(cloudMaskProcessing[sc.scene_identifier]);
                                const cmErr =
                                  cloudMaskError[sc.scene_identifier] || cmData?.error_message || null;
                                const cmStatus = isMasking
                                  ? 'processing'
                                  : cmErr
                                    ? 'failed'
                                    : cmData?.status ?? 'not_processed';
                                const qs = cmData?.quality_stats;

                                return (
                                  <div
                                    style={{
                                      marginTop: 4,
                                      padding: '6px 7px',
                                      borderRadius: 5,
                                      background: 'rgba(4, 9, 17, 0.65)',
                                      border: '1px solid rgba(245, 158, 11, 0.2)',
                                      display: 'flex',
                                      flexDirection: 'column',
                                      gap: 5,
                                    }}
                                  >
                                    <div
                                      className="mono"
                                      style={{
                                        display: 'flex',
                                        justifyContent: 'space-between',
                                        alignItems: 'center',
                                        gap: 6,
                                        fontSize: 9.2,
                                      }}
                                    >
                                      <span style={{ color: 'var(--text-primary)', fontWeight: 600 }}>
                                        Cloud Mask (SCL)
                                      </span>
                                      <button
                                        type="button"
                                        disabled={!canMask || isMasking}
                                        onClick={(e) => {
                                          e.stopPropagation();
                                          void handleProcessCloudMask(sc.scene_identifier);
                                        }}
                                        style={{
                                          display: 'inline-flex',
                                          alignItems: 'center',
                                          gap: 4,
                                          padding: '2px 7px',
                                          borderRadius: 4,
                                          border: '1px solid rgba(245, 158, 11, 0.4)',
                                          background: canMask
                                            ? 'rgba(245, 158, 11, 0.14)'
                                            : 'rgba(148, 163, 184, 0.08)',
                                          color: canMask ? '#fcd34d' : 'var(--text-muted)',
                                          fontSize: 9,
                                          fontWeight: 600,
                                          cursor: !canMask || isMasking ? 'not-allowed' : 'pointer',
                                        }}
                                      >
                                        {isMasking && <Loader2 size={9} className="cw-spin" />}
                                        {isMasking
                                          ? 'Masking…'
                                          : cmStatus === 'completed'
                                            ? 'Re-apply'
                                            : 'Apply Cloud Mask'}
                                      </button>
                                    </div>

                                    {!canMask && (
                                      <div style={{ fontSize: 8.8, color: 'var(--text-muted)' }}>
                                        Download SCL_20m and compute spectral indices to enable cloud masking.
                                      </div>
                                    )}

                                    {cmErr && (
                                      <div style={{ fontSize: 9, color: '#fca5a5', lineHeight: 1.3 }}>
                                        {cmErr}
                                      </div>
                                    )}

                                    {cmStatus === 'completed' && qs && (
                                      <>
                                        <div
                                          className="mono"
                                          style={{
                                            fontSize: 8.8,
                                            color: 'var(--text-secondary)',
                                            display: 'flex',
                                            flexWrap: 'wrap',
                                            gap: '4px 8px',
                                          }}
                                        >
                                          <span style={{ color: '#2dd4bf' }}>
                                            Clear: {qs.clear_pixel_pct.toFixed(1)}%
                                          </span>
                                          <span>Cloud: {qs.cloud_pixels.toLocaleString()}</span>
                                          <span>Shadow: {qs.shadow_pixels.toLocaleString()}</span>
                                          <span>Invalid: {qs.invalid_pixels.toLocaleString()}</span>
                                          <span>Water kept: {qs.water_pixels.toLocaleString()}</span>
                                        </div>
                                        <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
                                          {(cmData?.artifacts ?? []).map((art) => {
                                            const isActive =
                                              activeSpectralOverlay?.sceneIdentifier === sc.scene_identifier &&
                                              activeSpectralOverlay?.indexName === art.layer_name;
                                            const label =
                                              art.layer_name === 'CLOUD_MASK'
                                                ? 'Cloud Mask'
                                                : `${art.layer_name.replace('_CLOUD_MASKED', '')} (Masked)`;
                                            return (
                                              <button
                                                key={art.layer_name}
                                                type="button"
                                                onClick={(e) => {
                                                  e.stopPropagation();
                                                  if (!onSelectSpectralOverlay) return;
                                                  if (isActive) {
                                                    onSelectSpectralOverlay(null);
                                                  } else {
                                                    onSelectSpectralOverlay({
                                                      sceneIdentifier: sc.scene_identifier,
                                                      indexName: art.layer_name,
                                                      previewUrl: art.preview_url,
                                                      wgs84Bounds: art.wgs84_bounds,
                                                      formula: 'SCL Nearest-Neighbor Mask',
                                                      scientificNote: cmData.scl_limitations_note,
                                                      statistics: art.statistics,
                                                    });
                                                  }
                                                }}
                                                className="mono"
                                                style={{
                                                  padding: '2px 7px',
                                                  borderRadius: 4,
                                                  fontSize: 8.8,
                                                  fontWeight: 600,
                                                  cursor: 'pointer',
                                                  border: isActive
                                                    ? '1px solid rgba(245, 158, 11, 0.7)'
                                                    : '1px solid rgba(148, 163, 184, 0.28)',
                                                  background: isActive
                                                    ? 'rgba(245, 158, 11, 0.2)'
                                                    : 'rgba(15, 23, 42, 0.7)',
                                                  color: isActive ? '#fde68a' : 'var(--text-secondary)',
                                                }}
                                              >
                                                {label}
                                              </button>
                                            );
                                          })}
                                        </div>
                                        <div style={{ fontSize: 8.3, color: 'var(--text-muted)', lineHeight: 1.3 }}>
                                          SCL mask is automated quality control, not ground truth or plastic detection.
                                        </div>
                                      </>
                                    )}
                                  </div>
                                );
                              })()}

                              {(() => {
                                const downloaded = (band: string) =>
                                  assetsData.assets.some(
                                    (a) => a.band === band && a.download_status === 'completed'
                                  );
                                const canAlign =
                                  downloaded('B02') && downloaded('B06') && downloaded('B11');
                                const alData = alignmentMap[sc.scene_identifier];
                                const isAligning = Boolean(alignmentProcessing[sc.scene_identifier]);
                                const alErr =
                                  alignmentError[sc.scene_identifier] || alData?.error_message || null;
                                const alStatus = isAligning
                                  ? 'processing'
                                  : alErr
                                    ? 'failed'
                                    : alData?.status ?? 'not_processed';

                                return (
                                  <div
                                    style={{
                                      marginTop: 4,
                                      padding: '6px 7px',
                                      borderRadius: 5,
                                      background: 'rgba(4, 9, 17, 0.65)',
                                      border: '1px solid rgba(56, 189, 248, 0.2)',
                                      display: 'flex',
                                      flexDirection: 'column',
                                      gap: 5,
                                    }}
                                  >
                                    <div
                                      className="mono"
                                      style={{
                                        display: 'flex',
                                        justifyContent: 'space-between',
                                        alignItems: 'center',
                                        gap: 6,
                                        fontSize: 9.2,
                                      }}
                                    >
                                      <span style={{ color: 'var(--text-primary)', fontWeight: 600 }}>
                                        Align B06/B11 → 10m
                                      </span>
                                      <button
                                        type="button"
                                        disabled={!canAlign || isAligning}
                                        onClick={(e) => {
                                          e.stopPropagation();
                                          void handleProcessAlignment(sc.scene_identifier);
                                        }}
                                        style={{
                                          display: 'inline-flex',
                                          alignItems: 'center',
                                          gap: 4,
                                          padding: '2px 7px',
                                          borderRadius: 4,
                                          border: '1px solid rgba(56, 189, 248, 0.4)',
                                          background: canAlign
                                            ? 'rgba(56, 189, 248, 0.14)'
                                            : 'rgba(148, 163, 184, 0.08)',
                                          color: canAlign ? 'var(--accent-cyan)' : 'var(--text-muted)',
                                          fontSize: 9,
                                          fontWeight: 600,
                                          cursor: !canAlign || isAligning ? 'not-allowed' : 'pointer',
                                        }}
                                      >
                                        {isAligning && <Loader2 size={9} className="cw-spin" />}
                                        {isAligning
                                          ? 'Aligning…'
                                          : alStatus === 'completed'
                                            ? 'Re-align'
                                            : 'Align to B02 grid'}
                                      </button>
                                    </div>

                                    {!canAlign && (
                                      <div style={{ fontSize: 8.8, color: 'var(--text-muted)' }}>
                                        Download native 10m B02 and 20m B06/B11 to align onto the 10m grid.
                                      </div>
                                    )}

                                    {alErr && (
                                      <div style={{ fontSize: 9, color: '#fca5a5', lineHeight: 1.3 }}>
                                        {alErr}
                                      </div>
                                    )}

                                    {alStatus === 'completed' && alData && alData.artifacts.length > 0 && (
                                      <>
                                        <div
                                          className="mono"
                                          style={{
                                            fontSize: 8.8,
                                            color: 'var(--text-secondary)',
                                            display: 'flex',
                                            flexDirection: 'column',
                                            gap: 2,
                                          }}
                                        >
                                          {alData.artifacts.map((art) => (
                                            <span key={art.band}>
                                              {art.band}: native {art.effective_native_resolution_m}m →{' '}
                                              {art.destination_resolution_m}m grid ({art.resampling_method})
                                            </span>
                                          ))}
                                        </div>
                                        <div style={{ fontSize: 8.3, color: 'var(--text-muted)', lineHeight: 1.3 }}>
                                          {alData.native_resolution_note}
                                        </div>
                                      </>
                                    )}
                                  </div>
                                );
                              })()}

                              {/* Standard Sentinel-2 FDI (Biermann et al. 2020) & NDMI */}
                              {(() => {
                                const downloaded = (band: string) =>
                                  assetsData.assets.some(
                                    (a) => a.band === band && a.download_status === 'completed'
                                  );
                                const alignmentReady =
                                  alignmentMap[sc.scene_identifier]?.status === 'completed';
                                const canComputeStandard =
                                  downloaded('B04') && downloaded('B08') && alignmentReady;
                                const stdData = standardIndicesMap[sc.scene_identifier];
                                const isStdProc = Boolean(
                                  standardIndicesProcessing[sc.scene_identifier]
                                );
                                const stdErr =
                                  standardIndicesError[sc.scene_identifier] ||
                                  stdData?.error_message ||
                                  null;
                                const stdStatus = isStdProc
                                  ? 'processing'
                                  : stdErr
                                    ? 'failed'
                                    : stdData?.status ?? 'not_processed';

                                return (
                                  <div
                                    style={{
                                      marginTop: 4,
                                      padding: '6px 7px',
                                      borderRadius: 5,
                                      background: 'rgba(4, 9, 17, 0.65)',
                                      border: '1px solid rgba(244, 63, 94, 0.24)',
                                      display: 'flex',
                                      flexDirection: 'column',
                                      gap: 5,
                                    }}
                                  >
                                    <div
                                      className="mono"
                                      style={{
                                        display: 'flex',
                                        justifyContent: 'space-between',
                                        alignItems: 'center',
                                        gap: 6,
                                        fontSize: 9.2,
                                      }}
                                    >
                                      <span style={{ color: 'var(--text-primary)', fontWeight: 600 }}>
                                        Standard FDI & NDMI
                                      </span>
                                      <button
                                        type="button"
                                        disabled={!canComputeStandard || isStdProc}
                                        onClick={(e) => {
                                          e.stopPropagation();
                                          void handleProcessStandardIndices(sc.scene_identifier);
                                        }}
                                        style={{
                                          display: 'inline-flex',
                                          alignItems: 'center',
                                          gap: 4,
                                          padding: '2px 7px',
                                          borderRadius: 4,
                                          border: '1px solid rgba(244, 63, 94, 0.45)',
                                          background: canComputeStandard
                                            ? 'rgba(244, 63, 94, 0.14)'
                                            : 'rgba(148, 163, 184, 0.08)',
                                          color: canComputeStandard
                                            ? '#fda4af'
                                            : 'var(--text-muted)',
                                          fontSize: 9,
                                          fontWeight: 600,
                                          cursor:
                                            !canComputeStandard || isStdProc
                                              ? 'not-allowed'
                                              : 'pointer',
                                        }}
                                      >
                                        {isStdProc && <Loader2 size={9} className="cw-spin" />}
                                        {isStdProc
                                          ? 'Computing…'
                                          : stdStatus === 'completed'
                                            ? 'Recompute Standard'
                                            : 'Compute Standard FDI'}
                                      </button>
                                    </div>

                                    <div style={{ fontSize: 8.6, color: 'var(--text-muted)' }}>
                                      Inputs: B04, B08 (10m) + aligned B06, B11 (20m → 10m grid)
                                    </div>

                                    {!canComputeStandard && (
                                      <div style={{ fontSize: 8.8, color: '#fbbf24' }}>
                                        Download B04 & B08 and run B06/B11 alignment first.
                                      </div>
                                    )}

                                    {stdErr && (
                                      <div style={{ fontSize: 9, color: '#fca5a5', lineHeight: 1.3 }}>
                                        {stdErr}
                                      </div>
                                    )}

                                    {stdData && stdData.features.length > 0 && (
                                      <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                                        <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
                                          {stdData.features.map((feat) => {
                                            const isActive =
                                              activeSpectralOverlay?.sceneIdentifier ===
                                                sc.scene_identifier &&
                                              activeSpectralOverlay?.indexName === feat.formula_id;
                                            const btnLabel =
                                              feat.formula_id === 'FDI_STANDARD'
                                                ? 'Standard FDI'
                                                : feat.formula_id === 'FDI_GREEN_RED_EXPERIMENTAL'
                                                  ? 'Experimental Green–Red FDI'
                                                  : 'NDMI';
                                            return (
                                              <button
                                                key={feat.formula_id}
                                                type="button"
                                                onClick={(e) => {
                                                  e.stopPropagation();
                                                  if (!onSelectSpectralOverlay) return;
                                                  if (isActive) {
                                                    onSelectSpectralOverlay(null);
                                                  } else {
                                                    onSelectSpectralOverlay({
                                                      sceneIdentifier: sc.scene_identifier,
                                                      indexName: feat.formula_id,
                                                      previewUrl: feat.preview_url,
                                                      wgs84Bounds: feat.wgs84_bounds,
                                                      formula: feat.formula,
                                                      scientificNote: feat.scientific_note,
                                                      statistics: {
                                                        min: feat.min,
                                                        max: feat.max,
                                                        mean: feat.mean,
                                                        valid_pixel_count: feat.valid_pixel_count,
                                                        total_pixel_count: feat.total_pixel_count,
                                                        valid_pixel_pct: feat.valid_pixel_pct,
                                                      },
                                                    });
                                                  }
                                                }}
                                                className="mono"
                                                title={feat.scientific_note}
                                                style={{
                                                  padding: '2px 7px',
                                                  borderRadius: 4,
                                                  fontSize: 8.8,
                                                  fontWeight: 600,
                                                  cursor: 'pointer',
                                                  border: isActive
                                                    ? '1px solid rgba(244, 63, 94, 0.75)'
                                                    : '1px solid rgba(148, 163, 184, 0.28)',
                                                  background: isActive
                                                    ? 'rgba(244, 63, 94, 0.2)'
                                                    : 'rgba(15, 23, 42, 0.7)',
                                                  color: isActive ? '#fecdd3' : 'var(--text-secondary)',
                                                }}
                                              >
                                                {btnLabel}
                                              </button>
                                            );
                                          })}
                                        </div>

                                        <div
                                          className="mono"
                                          style={{
                                            fontSize: 8.5,
                                            color: 'var(--text-secondary)',
                                            display: 'flex',
                                            flexDirection: 'column',
                                            gap: 2,
                                          }}
                                        >
                                          {stdData.features.map((feat) => (
                                            <span key={feat.formula_id}>
                                              {feat.formula_id}: valid {feat.valid_pixel_pct.toFixed(1)}% · mean{' '}
                                              {feat.mean.toFixed(4)} ({feat.min.toFixed(3)} to {feat.max.toFixed(3)})
                                            </span>
                                          ))}
                                        </div>

                                        <div style={{ fontSize: 8.3, color: 'var(--text-muted)', lineHeight: 1.3 }}>
                                          Spectral indices identify reflectance patterns associated with floating materials. They cannot independently confirm plastic composition or identify individual plastic objects.
                                        </div>
                                      </div>
                                    )}
                                  </div>
                                );
                              })()}

                              {/* WATER-MASKED SPECTRAL PRODUCTS (SCL Class 6) */}
                              {(() => {
                                const sclDownloaded = assetsData.assets.some(
                                  (a) => a.band === 'SCL' && a.download_status === 'completed'
                                );
                                const b02Downloaded = assetsData.assets.some(
                                  (a) => a.band === 'B02' && a.download_status === 'completed'
                                );
                                const hasSpectral =
                                  standardIndicesMap[sc.scene_identifier]?.status === 'completed' ||
                                  sceneIndicesMap[sc.scene_identifier]?.status === 'completed';
                                const canWaterMask = sclDownloaded && b02Downloaded && hasSpectral;
                                const wmData = waterMaskMap[sc.scene_identifier];
                                const isWmProc = Boolean(
                                  waterMaskProcessing[sc.scene_identifier]
                                );
                                const wmErr =
                                  waterMaskError[sc.scene_identifier] ||
                                  wmData?.error_message ||
                                  null;
                                const wmStatus = isWmProc
                                  ? 'processing'
                                  : wmErr
                                    ? 'failed'
                                    : wmData?.status ?? 'not_processed';

                                return (
                                  <div
                                    style={{
                                      marginTop: 4,
                                      padding: '6px 7px',
                                      borderRadius: 5,
                                      background: 'rgba(4, 9, 17, 0.65)',
                                      border: '1px solid rgba(56, 189, 248, 0.28)',
                                      display: 'flex',
                                      flexDirection: 'column',
                                      gap: 5,
                                    }}
                                  >
                                    <div
                                      className="mono"
                                      style={{
                                        display: 'flex',
                                        justifyContent: 'space-between',
                                        alignItems: 'center',
                                        gap: 6,
                                        fontSize: 9.2,
                                      }}
                                    >
                                      <span style={{ color: 'var(--text-primary)', fontWeight: 600 }}>
                                        WATER-MASKED SPECTRAL PRODUCTS
                                      </span>
                                      <button
                                        type="button"
                                        disabled={!canWaterMask || isWmProc}
                                        onClick={(e) => {
                                          e.stopPropagation();
                                          void handleProcessWaterMask(sc.scene_identifier);
                                        }}
                                        style={{
                                          display: 'inline-flex',
                                          alignItems: 'center',
                                          gap: 4,
                                          padding: '2px 7px',
                                          borderRadius: 4,
                                          border: '1px solid rgba(56, 189, 248, 0.45)',
                                          background: canWaterMask
                                            ? 'rgba(56, 189, 248, 0.14)'
                                            : 'rgba(148, 163, 184, 0.08)',
                                          color: canWaterMask
                                            ? 'var(--accent-cyan)'
                                            : 'var(--text-muted)',
                                          fontSize: 9,
                                          fontWeight: 600,
                                          cursor:
                                            !canWaterMask || isWmProc ? 'not-allowed' : 'pointer',
                                        }}
                                      >
                                        {isWmProc && <Loader2 size={9} className="cw-spin" />}
                                        {isWmProc
                                          ? 'Masking Water…'
                                          : wmStatus === 'completed'
                                            ? 'Recompute Water Mask'
                                            : 'Generate Water Mask'}
                                      </button>
                                    </div>

                                    {!sclDownloaded ? (
                                      <div style={{ fontSize: 8.8, color: '#fbbf24' }}>
                                        Missing SCL_20m: download SCL_20m to enable strict SCL class-6 water masking.
                                      </div>
                                    ) : !hasSpectral ? (
                                      <div style={{ fontSize: 8.8, color: '#fbbf24' }}>
                                        Compute Standard FDI / NDMI or Experimental FDI before generating water-masked products.
                                      </div>
                                    ) : null}

                                    {wmErr && (
                                      <div style={{ fontSize: 9, color: '#fca5a5', lineHeight: 1.3 }}>
                                        {wmErr}
                                      </div>
                                    )}

                                    {wmStatus === 'completed' && wmData && (
                                      <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                                        <div
                                          className="mono"
                                          style={{
                                            fontSize: 8.6,
                                            color: '#7dd3fc',
                                            display: 'flex',
                                            flexWrap: 'wrap',
                                            gap: '4px 8px',
                                          }}
                                        >
                                          <span>Status: {wmData.status}</span>
                                          <span>
                                            Water pixels: {(wmData.water_pixels ?? 0).toLocaleString()}
                                          </span>
                                          <span>
                                            Water %: {(wmData.water_pixel_pct ?? 0).toFixed(2)}%
                                          </span>
                                        </div>

                                        <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
                                          {wmData.artifacts.map((art) => {
                                            const isActive =
                                              activeSpectralOverlay?.sceneIdentifier ===
                                                sc.scene_identifier &&
                                              activeSpectralOverlay?.indexName === art.layer_name;
                                            return (
                                              <button
                                                key={art.layer_name}
                                                type="button"
                                                onClick={(e) => {
                                                  e.stopPropagation();
                                                  if (!onSelectSpectralOverlay) return;
                                                  if (isActive) {
                                                    onSelectSpectralOverlay(null);
                                                  } else {
                                                    onSelectSpectralOverlay({
                                                      sceneIdentifier: sc.scene_identifier,
                                                      indexName: art.layer_name,
                                                      previewUrl: art.preview_url,
                                                      wgs84Bounds: art.wgs84_bounds,
                                                      formula: 'SCL Class 6 Water Mask (nearest-neighbor)',
                                                      scientificNote: wmData.disclaimer,
                                                      statistics:
                                                        art.min !== null &&
                                                        art.max !== null &&
                                                        art.mean !== null
                                                          ? {
                                                              min: art.min,
                                                              max: art.max,
                                                              mean: art.mean,
                                                              valid_pixel_count: art.valid_water_pixels,
                                                              total_pixel_count: art.total_pixels,
                                                              valid_pixel_pct: art.valid_pct,
                                                            }
                                                          : null,
                                                    });
                                                  }
                                                }}
                                                className="mono"
                                                style={{
                                                  padding: '2px 7px',
                                                  borderRadius: 4,
                                                  fontSize: 8.8,
                                                  fontWeight: 600,
                                                  cursor: 'pointer',
                                                  border: isActive
                                                    ? '1px solid rgba(56, 189, 248, 0.8)'
                                                    : '1px solid rgba(148, 163, 184, 0.28)',
                                                  background: isActive
                                                    ? 'rgba(56, 189, 248, 0.22)'
                                                    : 'rgba(15, 23, 42, 0.7)',
                                                  color: isActive ? '#bae6fd' : 'var(--text-secondary)',
                                                }}
                                              >
                                                {art.label}
                                              </button>
                                            );
                                          })}
                                        </div>

                                        <div style={{ fontSize: 8.3, color: 'var(--text-muted)', lineHeight: 1.3 }}>
                                          Water masking uses Sentinel-2 Scene Classification Layer class 6. It identifies pixels classified as water, including inland water bodies, and does not independently establish marine water or plastic presence.
                                        </div>
                                      </div>
                                    )}
                                  </div>
                                );
                              })()}

                              {/* SPECTRAL CONFOUNDER ANALYSIS */}
                              {(() => {
                                const downloaded = (band: string) =>
                                  assetsData.assets.some(
                                    (a) => a.band === band && a.download_status === 'completed'
                                  );
                                const bandsReady =
                                  downloaded('B02') &&
                                  downloaded('B03') &&
                                  downloaded('B04') &&
                                  downloaded('B08');
                                const ndviReady =
                                  sceneIndicesMap[sc.scene_identifier]?.status === 'completed';
                                const stdReady =
                                  standardIndicesMap[sc.scene_identifier]?.status === 'completed';
                                const wmReady =
                                  waterMaskMap[sc.scene_identifier]?.status === 'completed';
                                const canRunConfounders =
                                  bandsReady && ndviReady && stdReady && wmReady;

                                const confData = confoundersMap[sc.scene_identifier];
                                const isConfProc = Boolean(
                                  confoundersProcessing[sc.scene_identifier]
                                );
                                const confErr =
                                  confoundersError[sc.scene_identifier] ||
                                  confData?.error_message ||
                                  null;
                                const confStatus = isConfProc
                                  ? 'processing'
                                  : confErr
                                    ? 'failed'
                                    : confData?.status ?? 'not_processed';
                                const qSum = confData?.quality_summary;

                                return (
                                  <div
                                    style={{
                                      marginTop: 4,
                                      padding: '6px 7px',
                                      borderRadius: 5,
                                      background: 'rgba(4, 9, 17, 0.65)',
                                      border: '1px solid rgba(168, 85, 247, 0.28)',
                                      display: 'flex',
                                      flexDirection: 'column',
                                      gap: 5,
                                    }}
                                  >
                                    <div
                                      className="mono"
                                      style={{
                                        display: 'flex',
                                        justifyContent: 'space-between',
                                        alignItems: 'center',
                                        gap: 6,
                                        fontSize: 9.2,
                                      }}
                                    >
                                      <span style={{ color: 'var(--text-primary)', fontWeight: 600 }}>
                                        SPECTRAL CONFOUNDER ANALYSIS
                                      </span>
                                      <button
                                        type="button"
                                        disabled={!canRunConfounders || isConfProc}
                                        onClick={(e) => {
                                          e.stopPropagation();
                                          void handleProcessConfounders(sc.scene_identifier);
                                        }}
                                        style={{
                                          display: 'inline-flex',
                                          alignItems: 'center',
                                          gap: 4,
                                          padding: '2px 7px',
                                          borderRadius: 4,
                                          border: '1px solid rgba(168, 85, 247, 0.48)',
                                          background: canRunConfounders
                                            ? 'rgba(168, 85, 247, 0.16)'
                                            : 'rgba(148, 163, 184, 0.08)',
                                          color: canRunConfounders
                                            ? '#e9d5ff'
                                            : 'var(--text-muted)',
                                          fontSize: 9,
                                          fontWeight: 600,
                                          cursor:
                                            !canRunConfounders || isConfProc
                                              ? 'not-allowed'
                                              : 'pointer',
                                        }}
                                      >
                                        {isConfProc && <Loader2 size={9} className="cw-spin" />}
                                        {isConfProc
                                          ? 'Analyzing…'
                                          : confStatus === 'completed'
                                            ? 'Re-analyze Confounders'
                                            : 'Analyze Confounders'}
                                      </button>
                                    </div>

                                    {!canRunConfounders && (
                                      <div style={{ fontSize: 8.8, color: '#fbbf24' }}>
                                        Requires B02/B03/B04/B08, NDVI, Standard FDI, and Water Mask (SCL class 6).
                                      </div>
                                    )}

                                    {confErr && (
                                      <div style={{ fontSize: 9, color: '#fca5a5', lineHeight: 1.3 }}>
                                        {confErr}
                                      </div>
                                    )}

                                    {confStatus === 'completed' && confData && (
                                      <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                                        {qSum && (
                                          <div
                                            className="mono"
                                            style={{
                                              fontSize: 8.5,
                                              color: '#d8b4fe',
                                              display: 'flex',
                                              flexWrap: 'wrap',
                                              gap: '3px 8px',
                                            }}
                                          >
                                            <span>
                                              Valid clear water: {qSum.valid_clear_water_pixels.toLocaleString()}
                                            </span>
                                            <span>
                                              Ambiguous: {qSum.ambiguous_water_pixels.toLocaleString()}
                                            </span>
                                            <span>
                                              Cloud: {qSum.cloud_contaminated_pixels.toLocaleString()}
                                            </span>
                                            <span>
                                              Shadow: {qSum.shadow_contaminated_pixels.toLocaleString()}
                                            </span>
                                          </div>
                                        )}

                                        <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
                                          {confData.artifacts.map((art) => {
                                            const isActive =
                                              activeSpectralOverlay?.sceneIdentifier ===
                                                sc.scene_identifier &&
                                              activeSpectralOverlay?.indexName === art.layer_name;
                                            return (
                                              <button
                                                key={art.layer_name}
                                                type="button"
                                                onClick={(e) => {
                                                  e.stopPropagation();
                                                  if (!onSelectSpectralOverlay) return;
                                                  if (isActive) {
                                                    onSelectSpectralOverlay(null);
                                                  } else {
                                                    onSelectSpectralOverlay({
                                                      sceneIdentifier: sc.scene_identifier,
                                                      indexName: art.layer_name,
                                                      previewUrl: art.preview_url,
                                                      wgs84Bounds: art.wgs84_bounds,
                                                      formula: confData.algorithm_version,
                                                      scientificNote: art.scientific_note,
                                                      statistics:
                                                        art.min !== null &&
                                                        art.max !== null &&
                                                        art.mean !== null
                                                          ? {
                                                              min: art.min,
                                                              max: art.max,
                                                              mean: art.mean,
                                                              valid_pixel_count: art.valid_pixel_count,
                                                              total_pixel_count: art.total_pixel_count,
                                                              valid_pixel_pct: art.valid_pct,
                                                            }
                                                          : null,
                                                    });
                                                  }
                                                }}
                                                className="mono"
                                                title={art.scientific_note}
                                                style={{
                                                  padding: '2px 7px',
                                                  borderRadius: 4,
                                                  fontSize: 8.6,
                                                  fontWeight: 600,
                                                  cursor: 'pointer',
                                                  border: isActive
                                                    ? '1px solid rgba(168, 85, 247, 0.85)'
                                                    : '1px solid rgba(148, 163, 184, 0.28)',
                                                  background: isActive
                                                    ? 'rgba(168, 85, 247, 0.24)'
                                                    : 'rgba(15, 23, 42, 0.7)',
                                                  color: isActive ? '#f3e8ff' : 'var(--text-secondary)',
                                                }}
                                              >
                                                {art.label}
                                              </button>
                                            );
                                          })}
                                        </div>

                                        <div
                                          className="mono"
                                          style={{
                                            fontSize: 8.3,
                                            color: 'var(--text-secondary)',
                                            display: 'flex',
                                            flexDirection: 'column',
                                            gap: 1.5,
                                          }}
                                        >
                                          {confData.artifacts
                                            .filter((a) => a.mean !== null && a.min !== null && a.max !== null)
                                            .map((a) => (
                                              <span key={a.layer_name}>
                                                {a.label}: valid {a.valid_pct.toFixed(2)}% · mean{' '}
                                                {a.mean!.toFixed(3)} ({a.min!.toFixed(2)}–{a.max!.toFixed(2)})
                                              </span>
                                            ))}
                                        </div>

                                        <div style={{ fontSize: 8.3, color: 'var(--text-muted)', lineHeight: 1.3 }}>
                                          {confData.disclaimer}
                                        </div>
                                      </div>
                                    )}
                                  </div>
                                );
                              })()}

                              {(() => {
                                const candData = candidatesMap[sc.scene_identifier];
                                const isCandProc = Boolean(candidatesProcessing[sc.scene_identifier]);
                                const candErr = candidatesError[sc.scene_identifier];
                                const candList = Array.isArray(candData?.candidates)
                                  ? candData.candidates
                                  : [];
                                const selectedCand = candList.find(
                                  (c) => c.candidate_id === selectedCandidateId
                                );
                                return (
                                  <div
                                    style={{
                                      marginTop: 6,
                                      paddingTop: 6,
                                      borderTop: '1px solid rgba(255, 255, 255, 0.06)',
                                      display: 'flex',
                                      flexDirection: 'column',
                                      gap: 5,
                                    }}
                                  >
                                    <div
                                      style={{
                                        display: 'flex',
                                        alignItems: 'center',
                                        justifyContent: 'space-between',
                                        gap: 6,
                                      }}
                                    >
                                      <span
                                        className="mono"
                                        style={{
                                          fontSize: 9,
                                          fontWeight: 700,
                                          color: '#fbbf24',
                                          letterSpacing: '0.05em',
                                        }}
                                      >
                                        FLOATING MATERIAL CANDIDATES
                                      </span>
                                      <button
                                        type="button"
                                        disabled={isCandProc}
                                        onClick={() =>
                                          void handleProcessCandidates(sc.scene_identifier)
                                        }
                                        className="mono"
                                        style={{
                                          padding: '2px 7px',
                                          borderRadius: 4,
                                          border: '1px solid rgba(251, 191, 36, 0.45)',
                                          background: 'rgba(251, 191, 36, 0.14)',
                                          color: '#fde68a',
                                          fontSize: 8.8,
                                          fontWeight: 600,
                                          cursor: isCandProc ? 'not-allowed' : 'pointer',
                                        }}
                                      >
                                        {isCandProc
                                          ? 'Analyzing...'
                                          : candData?.status === 'completed'
                                            ? 'Re-analyze Candidates'
                                            : 'Analyze Candidates'}
                                      </button>
                                    </div>

                                    {isCandProc && (
                                      <div
                                        className="mono"
                                        style={{
                                          display: 'flex',
                                          alignItems: 'center',
                                          gap: 5,
                                          fontSize: 8.8,
                                          color: '#fde68a',
                                        }}
                                      >
                                        <Loader2 size={10} className="spin" />
                                        Extracting connected floating-material candidates...
                                      </div>
                                    )}

                                    {candErr && (
                                      <div
                                        className="mono"
                                        style={{
                                          display: 'flex',
                                          alignItems: 'center',
                                          justifyContent: 'space-between',
                                          gap: 6,
                                          padding: '4px 6px',
                                          borderRadius: 4,
                                          border: '1px solid rgba(239, 68, 68, 0.35)',
                                          background: 'rgba(239, 68, 68, 0.08)',
                                          fontSize: 8.6,
                                          color: '#fca5a5',
                                        }}
                                      >
                                        <span>{candErr}</span>
                                        <button
                                          type="button"
                                          onClick={() =>
                                            void handleProcessCandidates(sc.scene_identifier)
                                          }
                                          className="mono"
                                          style={{
                                            padding: '1px 5px',
                                            borderRadius: 3,
                                            border: '1px solid rgba(252, 165, 165, 0.4)',
                                            background: 'transparent',
                                            color: '#fecaca',
                                            fontSize: 8.3,
                                            cursor: 'pointer',
                                          }}
                                        >
                                          Retry
                                        </button>
                                      </div>
                                    )}

                                    {candData && candData.status === 'completed' && (
                                      <div
                                        style={{
                                          display: 'flex',
                                          flexDirection: 'column',
                                          gap: 5,
                                        }}
                                      >
                                        <div
                                          style={{
                                            display: 'flex',
                                            alignItems: 'center',
                                            justifyContent: 'space-between',
                                            gap: 6,
                                            flexWrap: 'wrap',
                                          }}
                                        >
                                          <span
                                            className="mono"
                                            style={{ fontSize: 8.8, color: '#fde68a', fontWeight: 600 }}
                                          >
                                            {candData.candidate_count} candidates ·{' '}
                                            {candData.total_candidate_area_m2.toFixed(0)} m² (
                                            {candData.total_candidate_area_ha.toFixed(3)} ha)
                                          </span>
                                          {onToggleCandidatesVisible && (
                                            <button
                                              type="button"
                                              onClick={onToggleCandidatesVisible}
                                              className="mono"
                                              style={{
                                                display: 'inline-flex',
                                                alignItems: 'center',
                                                gap: 4,
                                                padding: '2px 6px',
                                                borderRadius: 4,
                                                border: candidatesVisible
                                                  ? '1px solid rgba(251, 191, 36, 0.7)'
                                                  : '1px solid rgba(148, 163, 184, 0.3)',
                                                background: candidatesVisible
                                                  ? 'rgba(251, 191, 36, 0.2)'
                                                  : 'rgba(15, 23, 42, 0.65)',
                                                color: candidatesVisible
                                                  ? '#fef08a'
                                                  : 'var(--text-secondary)',
                                                fontSize: 8.5,
                                                cursor: 'pointer',
                                              }}
                                            >
                                              {candidatesVisible ? <Eye size={10} /> : <EyeOff size={10} />}
                                              {candidatesVisible ? 'Hide Candidates' : 'Show Candidates'}
                                            </button>
                                          )}
                                        </div>

                                        {candData.candidate_count === 0 ? (
                                          <div
                                            className="mono"
                                            style={{
                                              padding: '5px 7px',
                                              borderRadius: 4,
                                              border: '1px solid rgba(148, 163, 184, 0.2)',
                                              background: 'rgba(15, 23, 42, 0.5)',
                                              fontSize: 8.6,
                                              color: 'var(--text-secondary)',
                                            }}
                                          >
                                            No potential floating material candidates met the experimental thresholds.
                                          </div>
                                        ) : (
                                          <div
                                            style={{
                                              display: 'flex',
                                              flexDirection: 'column',
                                              gap: 3,
                                              maxHeight: 150,
                                              overflowY: 'auto',
                                            }}
                                          >
                                            {candList.map((cand) => {
                                              const isSel = cand.candidate_id === selectedCandidateId;
                                              return (
                                                <button
                                                  key={cand.candidate_id}
                                                  type="button"
                                                  onClick={() => onSelectCandidate?.(cand)}
                                                  className="mono"
                                                  style={{
                                                    textAlign: 'left',
                                                    padding: '4px 6px',
                                                    borderRadius: 4,
                                                    border: isSel
                                                      ? '1px solid rgba(253, 224, 71, 0.85)'
                                                      : '1px solid rgba(255, 255, 255, 0.08)',
                                                    background: isSel
                                                      ? 'rgba(251, 191, 36, 0.18)'
                                                      : 'rgba(15, 23, 42, 0.55)',
                                                    color: isSel ? '#fef9c3' : 'var(--text-primary)',
                                                    fontSize: 8.5,
                                                    cursor: 'pointer',
                                                    display: 'flex',
                                                    justifyContent: 'space-between',
                                                    gap: 6,
                                                  }}
                                                >
                                                  <span>
                                                    {cand.candidate_id} ({cand.pixel_count} px ·{' '}
                                                    {cand.estimated_area_m2.toFixed(0)} m²)
                                                  </span>
                                                  <span style={{ color: '#fbbf24' }}>
                                                    FDI {cand.mean_fdi_standard.toFixed(3)} · Amb{' '}
                                                    {cand.mean_spectral_ambiguity.toFixed(2)}
                                                  </span>
                                                </button>
                                              );
                                            })}
                                          </div>
                                        )}

                                        {selectedCand && (
                                          <div
                                            className="mono"
                                            style={{
                                              padding: '5px 7px',
                                              borderRadius: 4,
                                              border: '1px solid rgba(251, 191, 36, 0.35)',
                                              background: 'rgba(251, 191, 36, 0.08)',
                                              fontSize: 8.4,
                                              color: '#fef3c7',
                                              display: 'flex',
                                              flexDirection: 'column',
                                              gap: 2,
                                            }}
                                          >
                                            <div style={{ fontWeight: 700 }}>
                                              Selected: {selectedCand.candidate_id}
                                            </div>
                                            <div>
                                              Area: {selectedCand.estimated_area_m2.toFixed(1)} m² (
                                              {selectedCand.estimated_area_ha.toFixed(4)} ha) ·{' '}
                                              {selectedCand.pixel_count} px
                                            </div>
                                            <div>
                                              FDI mean {selectedCand.mean_fdi_standard.toFixed(4)} · max{' '}
                                              {selectedCand.max_fdi_standard.toFixed(4)}
                                            </div>
                                            <div>
                                              NDMI {selectedCand.mean_ndmi?.toFixed(3) ?? 'n/a'} · NDVI{' '}
                                              {selectedCand.mean_ndvi?.toFixed(3) ?? 'n/a'}
                                            </div>
                                            <div>
                                              Veg {selectedCand.mean_vegetation_like.toFixed(2)} · Bright{' '}
                                              {selectedCand.mean_bright_surface.toFixed(2)} · Turb{' '}
                                              {selectedCand.mean_turbidity_like.toFixed(2)} · Amb{' '}
                                              {selectedCand.mean_spectral_ambiguity.toFixed(2)}
                                            </div>
                                            <div style={{ color: '#fde68a' }}>
                                              {selectedCand.quality_note}
                                            </div>
                                          </div>
                                        )}

                                        <div
                                          className="mono"
                                          style={{ fontSize: 8.2, color: 'var(--text-secondary)' }}
                                        >
                                          Thresholds: FDI ≥ {candData.thresholds.fdi_min ?? 0.01} · Amb ≤{' '}
                                          {candData.thresholds.spectral_ambiguity_max ?? 0.75} · Veg ≤{' '}
                                          {candData.thresholds.vegetation_like_max ?? 0.65} · MinPx{' '}
                                          {candData.thresholds.min_pixel_count ?? 2}
                                        </div>

                                        <div
                                          style={{
                                            fontSize: 8.3,
                                            color: 'var(--text-muted)',
                                            lineHeight: 1.3,
                                          }}
                                        >
                                          {candData.disclaimer}
                                        </div>
                                      </div>
                                    )}
                                  </div>
                                );
                              })()}
                            </>
                          )}
                        </div>
                      )}
                    </div>
                  );
                })
              )}
            </div>
          )}
        </section>
      </div>
    </aside>
  );
};
