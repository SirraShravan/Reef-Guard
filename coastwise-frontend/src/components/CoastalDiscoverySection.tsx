import React, { useEffect, useState } from 'react';
import {
  ChevronDown,
  ChevronRight,
  Database,
  Download,
  Globe2,
  Loader2,
  Search,
  ShieldCheck,
} from 'lucide-react';
import { coastalService } from '../services/coastalService';
import type {
  CoastalAOIItem,
  CoastalSceneItem,
  CoastalSceneQualityResponse,
  DatasetRegistryItem,
} from '../types/coastal';

interface CoastalDiscoverySectionProps {
  onSelectCoastalAoi?: (aoi: CoastalAOIItem | null) => void;
  onSelectCoastalScene?: (scene: CoastalSceneItem | null) => void;
  onSceneAcquired?: () => void;
}

export const CoastalDiscoverySection: React.FC<CoastalDiscoverySectionProps> = ({
  onSelectCoastalAoi,
  onSelectCoastalScene,
  onSceneAcquired,
}) => {
  const [expanded, setExpanded] = useState(false);
  const [aois, setAois] = useState<CoastalAOIItem[]>([]);
  const [aoisLoading, setAoisLoading] = useState(false);
  const [aoisError, setAoisError] = useState<string | null>(null);
  const [selectedAoiId, setSelectedAoiId] = useState<string>('');

  const [dateFrom, setDateFrom] = useState<string>('2026-11-01');
  const [dateTo, setDateTo] = useState<string>('2026-12-16');
  const [maxCloud, setMaxCloud] = useState<number>(25);

  const [searchLoading, setSearchLoading] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [coastalScenes, setCoastalScenes] = useState<CoastalSceneItem[] | null>(null);
  const [selectedSceneId, setSelectedSceneId] = useState<string | null>(null);

  const [downloadingId, setDownloadingId] = useState<string | null>(null);
  const [downloadMsg, setDownloadMsg] = useState<Record<string, string>>({});
  const [downloadErr, setDownloadErr] = useState<Record<string, string>>({});
  const [qualityMap, setQualityMap] = useState<Record<string, CoastalSceneQualityResponse>>({});

  const [datasets, setDatasets] = useState<DatasetRegistryItem[]>([]);
  const [datasetsLoading, setDatasetsLoading] = useState(false);
  const [datasetsError, setDatasetsError] = useState<string | null>(null);

  const loadInitialData = async () => {
    setAoisLoading(true);
    setAoisError(null);
    setDatasetsLoading(true);
    setDatasetsError(null);
    try {
      const aoiRes = await coastalService.listAois();
      setAois(aoiRes.aois);
      if (aoiRes.aois.length > 0 && !selectedAoiId) {
        setSelectedAoiId(aoiRes.aois[0].aoi_id);
        onSelectCoastalAoi?.(aoiRes.aois[0]);
      }
    } catch (err: unknown) {
      setAoisError(err instanceof Error ? err.message : 'Failed to load coastal AOIs.');
    } finally {
      setAoisLoading(false);
    }

    try {
      const dsRes = await coastalService.listDatasets();
      setDatasets(dsRes.datasets);
    } catch (err: unknown) {
      setDatasetsError(err instanceof Error ? err.message : 'Failed to load dataset registry.');
    } finally {
      setDatasetsLoading(false);
    }
  };

  useEffect(() => {
    if (expanded && aois.length === 0 && !aoisLoading) {
      void loadInitialData();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [expanded]);

  const handleAoiChange = (nextId: string) => {
    setSelectedAoiId(nextId);
    const found = aois.find((a) => a.aoi_id === nextId) ?? null;
    onSelectCoastalAoi?.(found);
  };

  const handleSearch = async () => {
    if (!selectedAoiId || searchLoading) return;
    setSearchLoading(true);
    setSearchError(null);
    try {
      const res = await coastalService.searchCoastalScenes({
        aoi_id: selectedAoiId,
        date_from: `${dateFrom}T00:00:00Z`,
        date_to: `${dateTo}T23:59:59Z`,
        max_cloud_cover: maxCloud,
        limit: 10,
      });
      setCoastalScenes(res.scenes);
    } catch (err: unknown) {
      setSearchError(err instanceof Error ? err.message : 'Coastal STAC search failed.');
    } finally {
      setSearchLoading(false);
    }
  };

  const handleDownload = async (scene: CoastalSceneItem) => {
    setDownloadingId(scene.scene_identifier);
    setDownloadErr((prev) => ({ ...prev, [scene.scene_identifier]: '' }));
    try {
      const res = await coastalService.downloadCoastalScene(scene.scene_identifier);
      setDownloadMsg((prev) => ({
        ...prev,
        [scene.scene_identifier]: `Downloaded ${res.completed_count}/${res.requested_bands.length} bands`,
      }));
      const qual = await coastalService.getCoastalSceneQuality(scene.scene_identifier);
      setQualityMap((prev) => ({ ...prev, [scene.scene_identifier]: qual }));
      onSceneAcquired?.();
    } catch (err: unknown) {
      setDownloadErr((prev) => ({
        ...prev,
        [scene.scene_identifier]:
          err instanceof Error ? err.message : 'Band acquisition failed.',
      }));
    } finally {
      setDownloadingId(null);
    }
  };

  const selectedAoi = aois.find((a) => a.aoi_id === selectedAoiId) ?? null;

  return (
    <div
      style={{
        borderRadius: 7,
        border: '1px solid rgba(56, 189, 248, 0.28)',
        background: 'rgba(8, 20, 38, 0.72)',
        padding: '6px 8px',
        display: 'flex',
        flexDirection: 'column',
        gap: 6,
      }}
    >
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        className="mono"
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          background: 'transparent',
          border: 'none',
          color: '#38bdf8',
          fontSize: 9.8,
          fontWeight: 700,
          letterSpacing: '0.04em',
          cursor: 'pointer',
          padding: 0,
        }}
      >
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
          <Globe2 size={12} />
          COASTAL AOI DISCOVERY & DATASETS
        </span>
        {expanded ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
      </button>

      {expanded && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          {/* Coastal AOI Selection */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
            <label
              htmlFor="coastal-aoi-select"
              className="mono"
              style={{ fontSize: 8.8, color: 'var(--text-secondary)' }}
            >
              COASTAL AREA OF INTEREST (AOI)
            </label>
            {aoisLoading ? (
              <div className="mono" style={{ fontSize: 9, color: '#7dd3fc' }}>
                Loading coastal AOIs...
              </div>
            ) : aoisError ? (
              <div className="mono" style={{ fontSize: 8.8, color: '#fca5a5' }}>
                {aoisError}
              </div>
            ) : (
              <select
                id="coastal-aoi-select"
                aria-label="Coastal Area of Interest"
                value={selectedAoiId}
                onChange={(e) => handleAoiChange(e.target.value)}
                className="mono"
                style={{
                  padding: '4px 6px',
                  borderRadius: 4,
                  background: 'rgba(15, 23, 42, 0.9)',
                  border: '1px solid rgba(56, 189, 248, 0.35)',
                  color: 'var(--text-primary)',
                  fontSize: 9.2,
                }}
              >
                {aois.map((a) => (
                  <option key={a.aoi_id} value={a.aoi_id}>
                    {a.name} ({a.region})
                  </option>
                ))}
              </select>
            )}

            {selectedAoi && (
              <div
                className="mono"
                style={{
                  fontSize: 8.3,
                  color: 'var(--text-muted)',
                  lineHeight: 1.3,
                }}
              >
                {selectedAoi.water_regime_notes}
              </div>
            )}

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 64px', gap: 4 }}>
              <input
                type="date"
                aria-label="Date From"
                value={dateFrom}
                onChange={(e) => setDateFrom(e.target.value)}
                className="mono"
                style={{
                  padding: '3px 4px',
                  borderRadius: 4,
                  background: 'rgba(15, 23, 42, 0.9)',
                  border: '1px solid rgba(148, 163, 184, 0.25)',
                  color: 'var(--text-primary)',
                  fontSize: 8.5,
                }}
              />
              <input
                type="date"
                aria-label="Date To"
                value={dateTo}
                onChange={(e) => setDateTo(e.target.value)}
                className="mono"
                style={{
                  padding: '3px 4px',
                  borderRadius: 4,
                  background: 'rgba(15, 23, 42, 0.9)',
                  border: '1px solid rgba(148, 163, 184, 0.25)',
                  color: 'var(--text-primary)',
                  fontSize: 8.5,
                }}
              />
              <input
                type="number"
                aria-label="Max Cloud Cover %"
                min={0}
                max={100}
                value={maxCloud}
                onChange={(e) => setMaxCloud(Number(e.target.value))}
                className="mono"
                style={{
                  padding: '3px 4px',
                  borderRadius: 4,
                  background: 'rgba(15, 23, 42, 0.9)',
                  border: '1px solid rgba(148, 163, 184, 0.25)',
                  color: 'var(--text-primary)',
                  fontSize: 8.5,
                }}
              />
            </div>

            <button
              type="button"
              disabled={!selectedAoiId || searchLoading}
              onClick={() => void handleSearch()}
              className="mono"
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                gap: 5,
                padding: '5px 8px',
                borderRadius: 5,
                border: '1px solid rgba(56, 189, 248, 0.5)',
                background: 'rgba(56, 189, 248, 0.16)',
                color: '#7dd3fc',
                fontSize: 9.2,
                fontWeight: 600,
                cursor: searchLoading ? 'wait' : 'pointer',
              }}
            >
              {searchLoading ? <Loader2 size={11} className="cw-spin" /> : <Search size={11} />}
              {searchLoading ? 'Searching Coastal STAC...' : 'Search Coastal Scenes'}
            </button>
          </div>

          {searchError && (
            <div
              className="mono"
              style={{
                padding: '4px 6px',
                borderRadius: 4,
                border: '1px solid rgba(239, 68, 68, 0.4)',
                background: 'rgba(239, 68, 68, 0.1)',
                color: '#fca5a5',
                fontSize: 8.6,
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                gap: 6,
              }}
            >
              <span>{searchError}</span>
              <button
                type="button"
                onClick={() => void handleSearch()}
                className="mono"
                style={{
                  background: 'transparent',
                  border: '1px solid rgba(252, 165, 165, 0.4)',
                  color: '#fecaca',
                  fontSize: 8.2,
                  borderRadius: 3,
                  padding: '1px 5px',
                  cursor: 'pointer',
                }}
              >
                Retry
              </button>
            </div>
          )}

          {coastalScenes !== null && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
              {coastalScenes.length === 0 ? (
                <div
                  className="mono"
                  style={{
                    padding: '6px',
                    borderRadius: 4,
                    border: '1px dashed var(--border-medium)',
                    fontSize: 8.8,
                    color: 'var(--text-muted)',
                    textAlign: 'center',
                  }}
                >
                  No coastal Sentinel-2 scenes matched the AOI and cloud filter.
                </div>
              ) : (
                coastalScenes.map((sc) => {
                  const isSelected = selectedSceneId === sc.scene_identifier;
                  const isDl = downloadingId === sc.scene_identifier;
                  const qual = qualityMap[sc.scene_identifier];
                  return (
                    <div
                      key={sc.scene_identifier}
                      style={{
                        padding: '5px 6px',
                        borderRadius: 5,
                        border: isSelected
                          ? '1px solid rgba(56, 189, 248, 0.8)'
                          : '1px solid rgba(255, 255, 255, 0.08)',
                        background: isSelected
                          ? 'rgba(56, 189, 248, 0.12)'
                          : 'rgba(15, 23, 42, 0.6)',
                        display: 'flex',
                        flexDirection: 'column',
                        gap: 3,
                      }}
                    >
                      <button
                        type="button"
                        onClick={() => {
                          setSelectedSceneId(sc.scene_identifier);
                          onSelectCoastalScene?.(sc);
                        }}
                        className="mono"
                        style={{
                          textAlign: 'left',
                          background: 'transparent',
                          border: 'none',
                          padding: 0,
                          color: 'var(--text-primary)',
                          fontSize: 8.6,
                          fontWeight: 700,
                          cursor: 'pointer',
                          wordBreak: 'break-all',
                        }}
                      >
                        {sc.scene_identifier}
                      </button>

                      <div
                        className="mono"
                        style={{
                          display: 'flex',
                          justifyContent: 'space-between',
                          fontSize: 8.3,
                          color: 'var(--text-secondary)',
                        }}
                      >
                        <span>
                          {sc.acquired_at_utc.slice(0, 10)} · {sc.mgrs_tile ?? 'MGRS n/a'}
                        </span>
                        <span>
                          Cloud {sc.cloud_cover_pct?.toFixed(1) ?? 'n/a'}% · Offshore{' '}
                          {sc.suitability.offshore_intersection_pct.toFixed(0)}%
                        </span>
                      </div>

                      <div
                        className="mono"
                        style={{
                          display: 'flex',
                          justifyContent: 'space-between',
                          alignItems: 'center',
                          fontSize: 8.3,
                        }}
                      >
                        <span style={{ color: '#2dd4bf' }}>
                          Heuristic {sc.suitability.engineering_rank_score.toFixed(1)} (
                          {sc.suitability.suitability_tier}) · Bands {sc.available_bands.length}/8
                        </span>
                        <button
                          type="button"
                          disabled={isDl}
                          onClick={() => void handleDownload(sc)}
                          className="mono"
                          style={{
                            display: 'inline-flex',
                            alignItems: 'center',
                            gap: 3,
                            padding: '2px 6px',
                            borderRadius: 4,
                            border: '1px solid rgba(45, 212, 191, 0.45)',
                            background: 'rgba(20, 184, 166, 0.16)',
                            color: '#5eead4',
                            fontSize: 8.2,
                            cursor: isDl ? 'wait' : 'pointer',
                          }}
                        >
                          <Download size={9} />
                          {isDl ? 'Downloading...' : 'Acquire 7 Bands'}
                        </button>
                      </div>

                      {downloadMsg[sc.scene_identifier] && (
                        <div className="mono" style={{ fontSize: 8.2, color: '#5eead4' }}>
                          {downloadMsg[sc.scene_identifier]}
                        </div>
                      )}
                      {downloadErr[sc.scene_identifier] && (
                        <div className="mono" style={{ fontSize: 8.2, color: '#fca5a5' }}>
                          {downloadErr[sc.scene_identifier]}
                        </div>
                      )}
                      {qual && (
                        <div className="mono" style={{ fontSize: 8.1, color: '#bae6fd' }}>
                          Quality: downloaded={String(qual.imagery_downloaded)} · tile cloud=
                          {qual.tile_cloud_cover_pct ?? 'n/a'}%
                        </div>
                      )}
                    </div>
                  );
                })
              )}
            </div>
          )}

          {/* Dataset Registry */}
          <div
            style={{
              paddingTop: 6,
              borderTop: '1px solid rgba(255, 255, 255, 0.08)',
              display: 'flex',
              flexDirection: 'column',
              gap: 4,
            }}
          >
            <div
              className="mono"
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 5,
                fontSize: 9,
                fontWeight: 700,
                color: '#a78bfa',
              }}
            >
              <Database size={11} />
              PUBLIC DATASET REGISTRY ({datasets.length})
            </div>

            {datasetsLoading && (
              <div className="mono" style={{ fontSize: 8.5, color: 'var(--text-muted)' }}>
                Loading dataset registry...
              </div>
            )}
            {datasetsError && (
              <div className="mono" style={{ fontSize: 8.5, color: '#fca5a5' }}>
                {datasetsError}
              </div>
            )}

            {datasets.map((ds) => (
              <div
                key={ds.dataset_id}
                className="mono"
                style={{
                  padding: '4px 6px',
                  borderRadius: 4,
                  border: '1px solid rgba(167, 139, 250, 0.22)',
                  background: 'rgba(15, 23, 42, 0.55)',
                  fontSize: 8.3,
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 2,
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', fontWeight: 700, color: '#ddd6fe' }}>
                  <span>{ds.name}</span>
                  <span>{ds.spatial_resolution_m}m</span>
                </div>
                <div style={{ color: 'var(--text-secondary)' }}>
                  {ds.sensor} · {ds.classes.length} classes · {ds.download_status}
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between', color: 'var(--text-muted)' }}>
                  <span>License: {ds.license}</span>
                  <span style={{ display: 'inline-flex', alignItems: 'center', gap: 2, color: '#c4b5fd' }}>
                    <ShieldCheck size={9} /> {ds.sentinel2_compatibility}
                  </span>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
