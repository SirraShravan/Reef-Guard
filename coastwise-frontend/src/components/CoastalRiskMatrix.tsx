import React, { useMemo, useState } from 'react';
import {
  ArrowUpDown,
  ArrowUpRight,
  CheckCircle2,
  Download,
  ShieldAlert,
  X,
} from 'lucide-react';
import type { CoastalHotspot, VerificationStatus } from '../types/coastwise';
import { PRIORITY_META } from '../utils/classificationMeta';

interface CoastalRiskMatrixProps {
  hotspots: CoastalHotspot[];
  selectedHotspotId: string | null;
  onSelectHotspot: (hs: CoastalHotspot) => void;
  onClose: () => void;
  leftOffsetPx?: number;
  rightOffsetPx?: number;
}

type SortKey =
  | 'priority'
  | 'sectorName'
  | 'strandingProbability'
  | 'estimatedLoadKgPerKm'
  | 'verificationStatus';

const PRIORITY_RANK: Record<CoastalHotspot['priority'], number> = {
  P1: 1,
  P2: 2,
  P3: 3,
};

const downloadFile = (filename: string, content: string, mimeType: string) => {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
};

export const CoastalRiskMatrix: React.FC<CoastalRiskMatrixProps> = ({
  hotspots,
  selectedHotspotId,
  onSelectHotspot,
  onClose,
  leftOffsetPx = 328,
  rightOffsetPx = 372,
}) => {
  const [sortKey, setSortKey] = useState<SortKey>('strandingProbability');
  const [sortAsc, setSortAsc] = useState(false);
  const [statusFilter, setStatusFilter] = useState<'ALL' | VerificationStatus>('ALL');

  const filteredAndSorted = useMemo(() => {
    const filtered =
      statusFilter === 'ALL'
        ? hotspots
        : hotspots.filter((h) => h.verificationStatus === statusFilter);

    return [...filtered].sort((a, b) => {
      let cmp = 0;
      if (sortKey === 'priority') {
        cmp = PRIORITY_RANK[a.priority] - PRIORITY_RANK[b.priority];
      } else if (sortKey === 'strandingProbability') {
        cmp = a.strandingProbability - b.strandingProbability;
      } else if (sortKey === 'estimatedLoadKgPerKm') {
        cmp = a.estimatedLoadKgPerKm - b.estimatedLoadKgPerKm;
      } else if (sortKey === 'sectorName') {
        cmp = a.sectorName.localeCompare(b.sectorName);
      } else {
        cmp = a.verificationStatus.localeCompare(b.verificationStatus);
      }
      return sortAsc ? cmp : -cmp;
    });
  }, [hotspots, sortKey, sortAsc, statusFilter]);

  const handleSort = (key: SortKey) => {
    if (sortKey === key) {
      setSortAsc((prev) => !prev);
    } else {
      setSortKey(key);
      setSortAsc(key === 'priority' || key === 'sectorName');
    }
  };

  const handleExportCsv = () => {
    const headers = [
      'id',
      'priority',
      'sectorName',
      'stateOrRegion',
      'strandingProbability',
      'predictedArrivalWindow',
      'estimatedLoadKgPerKm',
      'coastlineLengthKm',
      'verificationStatus',
      'longitude',
      'latitude',
    ];
    const rows = filteredAndSorted.map((h) =>
      [
        h.id,
        h.priority,
        `"${h.sectorName.replace(/"/g, '""')}"`,
        `"${h.stateOrRegion.replace(/"/g, '""')}"`,
        h.strandingProbability.toFixed(2),
        `"${h.predictedArrivalWindow}"`,
        h.estimatedLoadKgPerKm,
        h.coastlineLengthKm,
        `"${h.verificationStatus}"`,
        h.coordinates[0],
        h.coordinates[1],
      ].join(',')
    );
    downloadFile('coastwise-coastal-risk.csv', [headers.join(','), ...rows].join('\n'), 'text/csv');
  };

  const handleExportGeoJson = () => {
    const fc = {
      type: 'FeatureCollection',
      features: filteredAndSorted.map((h) => ({
        type: 'Feature',
        properties: {
          id: h.id,
          priority: h.priority,
          sectorName: h.sectorName,
          stateOrRegion: h.stateOrRegion,
          strandingProbability: h.strandingProbability,
          predictedArrivalWindow: h.predictedArrivalWindow,
          estimatedLoadKgPerKm: h.estimatedLoadKgPerKm,
          verificationStatus: h.verificationStatus,
        },
        geometry: {
          type: 'LineString',
          coordinates: h.coastlineSegment,
        },
      })),
    };
    downloadFile(
      'coastwise-coastal-risk.geojson',
      JSON.stringify(fc, null, 2),
      'application/geo+json'
    );
  };

  return (
    <div
      style={{
        position: 'absolute',
        top: 12,
        left: leftOffsetPx,
        right: rightOffsetPx,
        zIndex: 18,
        background: 'var(--bg-panel)',
        backdropFilter: 'blur(16px)',
        border: '1px solid var(--border-medium)',
        borderRadius: 'var(--radius-lg)',
        boxShadow: 'var(--shadow-hud)',
        overflow: 'hidden',
        maxHeight: 300,
        display: 'flex',
        flexDirection: 'column',
      }}
    >
      <div
        style={{
          padding: '8px 12px',
          borderBottom: '1px solid var(--border-subtle)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 10,
          flexWrap: 'wrap',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <ShieldAlert size={15} color="#ef4444" />
          <span style={{ fontSize: 12, fontWeight: 600, letterSpacing: '0.04em' }}>
            COASTAL PRIORITY MATRIX
          </span>
          <span className="mono" style={{ fontSize: 10, color: 'var(--text-muted)' }}>
            ({filteredAndSorted.length}/{hotspots.length})
          </span>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
          <select
            aria-label="Filter by verification status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value as 'ALL' | VerificationStatus)}
            style={{
              background: 'var(--bg-surface)',
              color: 'var(--text-primary)',
              border: '1px solid var(--border-subtle)',
              borderRadius: 5,
              padding: '3px 7px',
              fontSize: 10.5,
              outline: 'none',
              cursor: 'pointer',
            }}
          >
            <option value="ALL" style={{ background: '#08111e' }}>
              All Statuses
            </option>
            <option value="Pending Verification" style={{ background: '#08111e' }}>
              Pending Verification
            </option>
            <option value="Field Team Dispatched" style={{ background: '#08111e' }}>
              Field Team Dispatched
            </option>
            <option value="Verified Plastic" style={{ background: '#08111e' }}>
              Verified Plastic
            </option>
            <option value="Natural Debris" style={{ background: '#08111e' }}>
              Natural Debris
            </option>
          </select>

          <button
            onClick={handleExportCsv}
            title="Export filtered sectors to CSV"
            className="mono"
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 4,
              padding: '3px 7px',
              borderRadius: 5,
              border: '1px solid var(--border-subtle)',
              background: 'var(--bg-surface)',
              color: 'var(--text-secondary)',
              fontSize: 10,
              cursor: 'pointer',
            }}
          >
            <Download size={10} />
            CSV
          </button>

          <button
            onClick={handleExportGeoJson}
            title="Export filtered sectors to GeoJSON"
            className="mono"
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 4,
              padding: '3px 7px',
              borderRadius: 5,
              border: '1px solid var(--border-subtle)',
              background: 'var(--bg-surface)',
              color: 'var(--text-secondary)',
              fontSize: 10,
              cursor: 'pointer',
            }}
          >
            <Download size={10} />
            GeoJSON
          </button>

          <button
            onClick={onClose}
            title="Minimize Priority Matrix"
            aria-label="Minimize Priority Matrix"
            style={{
              background: 'transparent',
              border: 'none',
              color: 'var(--text-secondary)',
              cursor: 'pointer',
              padding: 2,
            }}
          >
            <X size={15} />
          </button>
        </div>
      </div>

      <div style={{ overflow: 'auto', flex: 1 }}>
        {filteredAndSorted.length === 0 ? (
          <div
            style={{
              padding: '22px 14px',
              textAlign: 'center',
              fontSize: 12,
              color: 'var(--text-muted)',
            }}
          >
            No coastal sectors match the selected verification status.
          </div>
        ) : (
          <table style={{ width: '100%', minWidth: 540, borderCollapse: 'collapse', fontSize: 11.5 }}>
            <thead>
              <tr
                className="mono"
                style={{
                  textAlign: 'left',
                  fontSize: 10,
                  color: 'var(--text-muted)',
                  borderBottom: '1px solid var(--border-subtle)',
                  background: 'rgba(6, 13, 24, 0.5)',
                }}
              >
                <th style={{ padding: '7px 12px' }}>
                  <button
                    onClick={() => handleSort('priority')}
                    style={{
                      background: 'transparent',
                      border: 'none',
                      color: sortKey === 'priority' ? 'var(--accent-cyan)' : 'inherit',
                      font: 'inherit',
                      cursor: 'pointer',
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: 4,
                      padding: 0,
                    }}
                  >
                    PRIORITY <ArrowUpDown size={10} />
                  </button>
                </th>
                <th style={{ padding: '7px 10px' }}>
                  <button
                    onClick={() => handleSort('sectorName')}
                    style={{
                      background: 'transparent',
                      border: 'none',
                      color: sortKey === 'sectorName' ? 'var(--accent-cyan)' : 'inherit',
                      font: 'inherit',
                      cursor: 'pointer',
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: 4,
                      padding: 0,
                    }}
                  >
                    COASTAL SECTOR <ArrowUpDown size={10} />
                  </button>
                </th>
                <th style={{ padding: '7px 10px' }}>
                  <button
                    onClick={() => handleSort('strandingProbability')}
                    style={{
                      background: 'transparent',
                      border: 'none',
                      color:
                        sortKey === 'strandingProbability' ? 'var(--accent-cyan)' : 'inherit',
                      font: 'inherit',
                      cursor: 'pointer',
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: 4,
                      padding: 0,
                    }}
                  >
                    STRANDING <ArrowUpDown size={10} />
                  </button>
                </th>
                <th style={{ padding: '7px 10px' }}>ETA WINDOW</th>
                <th style={{ padding: '7px 10px' }}>
                  <button
                    onClick={() => handleSort('estimatedLoadKgPerKm')}
                    style={{
                      background: 'transparent',
                      border: 'none',
                      color:
                        sortKey === 'estimatedLoadKgPerKm' ? 'var(--accent-cyan)' : 'inherit',
                      font: 'inherit',
                      cursor: 'pointer',
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: 4,
                      padding: 0,
                    }}
                  >
                    EST. LOAD <ArrowUpDown size={10} />
                  </button>
                </th>
                <th style={{ padding: '7px 10px' }}>
                  <button
                    onClick={() => handleSort('verificationStatus')}
                    style={{
                      background: 'transparent',
                      border: 'none',
                      color:
                        sortKey === 'verificationStatus' ? 'var(--accent-cyan)' : 'inherit',
                      font: 'inherit',
                      cursor: 'pointer',
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: 4,
                      padding: 0,
                    }}
                  >
                    STATUS <ArrowUpDown size={10} />
                  </button>
                </th>
                <th style={{ padding: '7px 12px', textAlign: 'right' }}>FOCUS</th>
              </tr>
            </thead>
            <tbody>
              {filteredAndSorted.map((hs) => {
                const pMeta = PRIORITY_META[hs.priority];
                const selected = hs.id === selectedHotspotId;
                return (
                  <tr
                    key={hs.id}
                    onClick={() => onSelectHotspot(hs)}
                    style={{
                      cursor: 'pointer',
                      borderBottom: '1px solid rgba(56, 189, 248, 0.07)',
                      background: selected ? 'rgba(56, 189, 248, 0.12)' : 'transparent',
                    }}
                  >
                    <td style={{ padding: '8px 12px' }}>
                      <span
                        className="mono"
                        style={{
                          fontSize: 9.5,
                          fontWeight: 700,
                          padding: '2px 6px',
                          borderRadius: 4,
                          color: pMeta.color,
                          background: pMeta.bg,
                        }}
                      >
                        {hs.priority}
                      </span>
                    </td>
                    <td style={{ padding: '8px 10px' }}>
                      <div style={{ fontWeight: 600, color: 'var(--text-primary)' }}>
                        {hs.sectorName}
                      </div>
                      <div style={{ fontSize: 10, color: 'var(--text-muted)' }}>
                        {hs.stateOrRegion} · {hs.sensitivityTags.slice(0, 2).join(', ')}
                      </div>
                    </td>
                    <td className="mono" style={{ padding: '8px 10px', fontWeight: 600 }}>
                      {Math.round(hs.strandingProbability * 100)}%
                    </td>
                    <td className="mono" style={{ padding: '8px 10px', color: 'var(--text-secondary)' }}>
                      {hs.predictedArrivalWindow}
                    </td>
                    <td className="mono" style={{ padding: '8px 10px', color: 'var(--text-secondary)' }}>
                      {hs.estimatedLoadKgPerKm} kg/km
                    </td>
                    <td style={{ padding: '8px 10px' }}>
                      <span
                        style={{
                          display: 'inline-flex',
                          alignItems: 'center',
                          gap: 4,
                          fontSize: 10.5,
                          color:
                            hs.verificationStatus === 'Verified Plastic'
                              ? '#2dd4bf'
                              : hs.verificationStatus === 'Field Team Dispatched'
                                ? '#fbbf24'
                                : 'var(--text-secondary)',
                        }}
                      >
                        <CheckCircle2 size={11} />
                        {hs.verificationStatus}
                      </span>
                    </td>
                    <td style={{ padding: '8px 12px', textAlign: 'right' }}>
                      <ArrowUpRight size={14} color="var(--accent-cyan)" />
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
};
