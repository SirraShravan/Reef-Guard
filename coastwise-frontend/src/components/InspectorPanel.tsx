import React, { useState } from 'react';
import {
  Activity,
  Bot,
  CheckCircle2,
  Compass,
  Navigation,
  Satellite,
  ShieldAlert,
  Waves,
  Wind,
  X,
} from 'lucide-react';
import type {
  CoastalHotspot,
  DebrisClass,
  DetectionFeature,
  SpectralBandPoint,
  VerificationStatus,
} from '../types/coastwise';
import { CLASS_META, PRIORITY_META, formatCoords } from '../utils/classificationMeta';

interface InspectorPanelProps {
  detection: DetectionFeature | null;
  hotspot: CoastalHotspot | null;
  onClose: () => void;
  onSimulateDrift: (detectionId: string) => void;
  onAskCopilot: (prompt: string) => void;
  onUpdateHotspotStatus: (hotspotId: string, status: VerificationStatus) => void;
  onSelectDetectionById: (detectionId: string) => void;
}

const SpectralChart: React.FC<{ data: SpectralBandPoint[] }> = ({ data }) => {
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);
  if (data.length === 0) {
    return (
      <div
        className="mono"
        style={{
          padding: '18px 8px',
          textAlign: 'center',
          fontSize: 10.5,
          color: 'var(--text-muted)',
        }}
      >
        No spectral band measurements recorded for this detection.
      </div>
    );
  }

  const width = 300;
  const height = 112;
  const padL = 30;
  const padR = 10;
  const padT = 10;
  const padB = 22;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;

  const getX = (i: number) =>
    data.length === 1 ? padL + plotW / 2 : padL + (i / (data.length - 1)) * plotW;

  const rawMax = Math.max(
    0.08,
    ...data.flatMap((d) => [d.observed, d.plasticRef, d.seaweedRef])
  );
  const maxVal = Math.ceil(rawMax * 20) / 20 + 0.02;
  const ticks = [0.25, 0.5, 0.75, 1].map((f) => Number((maxVal * f).toFixed(3)));

  const toPoints = (getter: (d: SpectralBandPoint) => number) =>
    data
      .map((d, i) => {
        const x = getX(i);
        const y = padT + plotH - (Math.min(maxVal, getter(d)) / maxVal) * plotH;
        return `${x.toFixed(1)},${y.toFixed(1)}`;
      })
      .join(' ');

  const hovered = hoveredIdx !== null ? data[hoveredIdx] : null;

  return (
    <div>
      <svg
        width="100%"
        viewBox={`0 0 ${width} ${height}`}
        style={{ overflow: 'visible', display: 'block' }}
        onMouseLeave={() => setHoveredIdx(null)}
      >
        {ticks.map((tick) => {
          const y = padT + plotH - (tick / maxVal) * plotH;
          return (
            <g key={tick}>
              <line
                x1={padL}
                y1={y}
                x2={width - padR}
                y2={y}
                stroke="rgba(56,189,248,0.1)"
                strokeDasharray="2 3"
              />
              <text
                x={padL - 4}
                y={y + 3}
                textAnchor="end"
                fill="#5d7494"
                fontSize="8"
                fontFamily="JetBrains Mono, monospace"
              >
                {tick.toFixed(2)}
              </text>
            </g>
          );
        })}

        {/* Reference curves */}
        <polyline
          fill="none"
          stroke="rgba(34,197,94,0.55)"
          strokeWidth="1.4"
          strokeDasharray="3 3"
          points={toPoints((d) => d.seaweedRef)}
        />
        <polyline
          fill="none"
          stroke="rgba(255,90,54,0.45)"
          strokeWidth="1.4"
          strokeDasharray="3 3"
          points={toPoints((d) => d.plasticRef)}
        />
        {/* Observed */}
        <polyline
          fill="none"
          stroke="#38bdf8"
          strokeWidth="2.2"
          points={toPoints((d) => d.observed)}
        />

        {hoveredIdx !== null && (
          <line
            x1={getX(hoveredIdx)}
            y1={padT}
            x2={getX(hoveredIdx)}
            y2={padT + plotH}
            stroke="rgba(56,189,248,0.45)"
            strokeWidth="1"
          />
        )}

        {data.map((d, i) => {
          const x = getX(i);
          const y = padT + plotH - (Math.min(maxVal, d.observed) / maxVal) * plotH;
          const isHovered = hoveredIdx === i;
          return (
            <g key={d.band} onMouseEnter={() => setHoveredIdx(i)} style={{ cursor: 'crosshair' }}>
              <rect x={x - 16} y={padT} width={32} height={plotH + 16} fill="transparent" />
              <circle
                cx={x}
                cy={y}
                r={isHovered ? 4 : 2.6}
                fill={isHovered ? '#e6f1ff' : '#38bdf8'}
                stroke="#040911"
                strokeWidth="1"
              />
              <text
                x={x}
                y={height - 5}
                textAnchor="middle"
                fill={isHovered ? '#38bdf8' : '#94a9c9'}
                fontSize="8.5"
                fontWeight={isHovered ? '700' : '400'}
                fontFamily="JetBrains Mono, monospace"
              >
                {d.band}
              </text>
            </g>
          );
        })}
      </svg>
      <div
        className="mono"
        style={{
          marginTop: 4,
          minHeight: 16,
          fontSize: 9.8,
          color: 'var(--text-secondary)',
          display: 'flex',
          justifyContent: 'space-between',
        }}
      >
        {hovered ? (
          <>
            <span style={{ color: 'var(--accent-cyan)', fontWeight: 600 }}>
              {hovered.band} ({hovered.wavelengthNm} nm)
            </span>
            <span>
              Obs {hovered.observed.toFixed(3)} · Pl {hovered.plasticRef.toFixed(3)} · Sw{' '}
              {hovered.seaweedRef.toFixed(3)}
            </span>
          </>
        ) : (
          <span style={{ color: 'var(--text-muted)' }}>Hover band for reflectance readout</span>
        )}
      </div>
    </div>
  );
};

export const InspectorPanel: React.FC<InspectorPanelProps> = ({
  detection,
  hotspot,
  onClose,
  onSimulateDrift,
  onAskCopilot,
  onUpdateHotspotStatus,
  onSelectDetectionById,
}) => {
  if (!detection && !hotspot) return null;

  return (
    <aside
      className="cw-right-inspector"
      style={{
        position: 'absolute',
        top: 12,
        right: 12,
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
          padding: '10px 13px',
          borderBottom: '1px solid var(--border-subtle)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 7 }}>
          {detection ? (
            <Satellite size={15} color="var(--accent-cyan)" />
          ) : (
            <ShieldAlert size={15} color="#ef4444" />
          )}
          <span className="mono" style={{ fontSize: 11.5, fontWeight: 600 }}>
            {detection ? detection.id : hotspot?.id}
          </span>
        </div>
        <button
          onClick={onClose}
          title="Close Inspector"
          style={{
            background: 'transparent',
            border: 'none',
            color: 'var(--text-secondary)',
            cursor: 'pointer',
            padding: 2,
          }}
        >
          <X size={16} />
        </button>
      </div>

      {/* Body */}
      <div
        style={{
          flex: 1,
          overflowY: 'auto',
          padding: '12px 13px',
          display: 'flex',
          flexDirection: 'column',
          gap: 14,
        }}
      >
        {detection && (
          <>
            {/* Title & Classification Badge */}
            <div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap', marginBottom: 6 }}>
                <span
                  className="mono"
                  style={{
                    fontSize: 10.5,
                    fontWeight: 700,
                    padding: '2px 8px',
                    borderRadius: 5,
                    color: CLASS_META[detection.classification].color,
                    background: CLASS_META[detection.classification].bg,
                    border: `1px solid ${CLASS_META[detection.classification].color}55`,
                  }}
                >
                  {CLASS_META[detection.classification].label.toUpperCase()}
                </span>
                <span className="mono" style={{ fontSize: 11, color: 'var(--text-primary)', fontWeight: 600 }}>
                  {Math.round(detection.confidence * 100)}% conf
                </span>
                {detection.isSynthetic !== undefined && (
                  <span
                    className="mono"
                    style={{
                      fontSize: 9.5,
                      padding: '1px 6px',
                      borderRadius: 4,
                      background: detection.isSynthetic
                        ? 'rgba(245, 158, 11, 0.16)'
                        : 'rgba(20, 184, 166, 0.16)',
                      color: detection.isSynthetic ? '#fbbf24' : '#2dd4bf',
                      border: detection.isSynthetic
                        ? '1px solid rgba(245, 158, 11, 0.35)'
                        : '1px solid rgba(45, 212, 191, 0.35)',
                    }}
                  >
                    {detection.isSynthetic ? 'SYNTHETIC DEMO' : 'REAL OBS'}
                  </span>
                )}
              </div>
              <h3 style={{ margin: '0 0 4px', fontSize: 14.5, fontWeight: 600 }}>
                {detection.name}
              </h3>
              <div className="mono" style={{ fontSize: 11, color: 'var(--text-secondary)' }}>
                {formatCoords(detection.coordinates)} · {detection.sensor}
              </div>
              <div className="mono" style={{ fontSize: 10, color: 'var(--text-muted)', marginTop: 2 }}>
                Acquired {detection.acquiredAtUtc.replace('T', ' ').replace('Z', ' UTC')}
              </div>
            </div>

            {/* Key Physical Metrics */}
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
              <div
                style={{
                  background: 'rgba(14,27,46,0.65)',
                  border: '1px solid var(--border-subtle)',
                  borderRadius: 8,
                  padding: '8px 10px',
                }}
              >
                <div style={{ fontSize: 10, color: 'var(--text-muted)' }}>ESTIMATED AREA</div>
                <div className="mono" style={{ fontSize: 15, fontWeight: 600, marginTop: 2 }}>
                  {(detection.areaM2 / 10000).toFixed(2)} ha
                </div>
                <div className="mono" style={{ fontSize: 10, color: 'var(--text-secondary)' }}>
                  {detection.areaM2.toLocaleString()} m²
                </div>
              </div>
              <div
                style={{
                  background: 'rgba(14,27,46,0.65)',
                  border: '1px solid var(--border-subtle)',
                  borderRadius: 8,
                  padding: '8px 10px',
                }}
              >
                <div style={{ fontSize: 10, color: 'var(--text-muted)' }}>EST. PLASTIC LOAD</div>
                <div className="mono" style={{ fontSize: 15, fontWeight: 600, marginTop: 2 }}>
                  {detection.estimatedMassKg > 0
                    ? `${(detection.estimatedMassKg / 1000).toFixed(2)} t`
                    : '0.00 t'}
                </div>
                <div className="mono" style={{ fontSize: 10, color: 'var(--text-secondary)' }}>
                  {detection.estimatedMassKg.toLocaleString()} kg
                </div>
              </div>
            </div>

            {/* Class Disambiguation */}
            <div
              style={{
                background: 'rgba(14,27,46,0.55)',
                border: '1px solid var(--border-subtle)',
                borderRadius: 8,
                padding: '10px',
              }}
            >
              <div
                style={{
                  fontSize: 10.5,
                  fontWeight: 600,
                  color: 'var(--text-muted)',
                  textTransform: 'uppercase',
                  marginBottom: 8,
                }}
              >
                AI Class Disambiguation
              </div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                {(Object.keys(detection.classProbabilities) as DebrisClass[]).map((cls) => {
                  const prob = detection.classProbabilities[cls];
                  const meta = CLASS_META[cls];
                  return (
                    <div key={cls} style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                      <span style={{ width: 84, fontSize: 11, color: 'var(--text-secondary)' }}>
                        {meta.shortLabel}
                      </span>
                      <div
                        style={{
                          flex: 1,
                          height: 6,
                          borderRadius: 99,
                          background: 'rgba(255,255,255,0.06)',
                          overflow: 'hidden',
                        }}
                      >
                        <div
                          style={{
                            width: `${Math.round(prob * 100)}%`,
                            height: '100%',
                            background: meta.color,
                            borderRadius: 99,
                          }}
                        />
                      </div>
                      <span className="mono" style={{ width: 34, textAlign: 'right', fontSize: 10.5 }}>
                        {Math.round(prob * 100)}%
                      </span>
                    </div>
                  );
                })}
              </div>
            </div>

            {/* Spectral & SAR Signature */}
            <div
              style={{
                background: 'rgba(14,27,46,0.55)',
                border: '1px solid var(--border-subtle)',
                borderRadius: 8,
                padding: '10px',
              }}
            >
              <div
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  marginBottom: 6,
                }}
              >
                <span
                  style={{
                    fontSize: 10.5,
                    fontWeight: 600,
                    color: 'var(--text-muted)',
                    textTransform: 'uppercase',
                  }}
                >
                  Spectral Profile (S2 MSI)
                </span>
                <div className="mono" style={{ display: 'flex', gap: 8, fontSize: 9.5 }}>
                  <span style={{ color: '#38bdf8' }}>— Obs</span>
                  <span style={{ color: '#ff5a36' }}>-- Plastic</span>
                  <span style={{ color: '#22c55e' }}>-- Seaweed</span>
                </div>
              </div>
              <SpectralChart data={detection.spectralProfile} />

              <div
                className="mono"
                style={{
                  display: 'grid',
                  gridTemplateColumns: 'repeat(4, 1fr)',
                  gap: 6,
                  marginTop: 8,
                  paddingTop: 8,
                  borderTop: '1px solid var(--border-subtle)',
                  fontSize: 10,
                }}
              >
                <div>
                  <div style={{ color: 'var(--text-muted)' }}>FDI</div>
                  <div style={{ fontWeight: 600 }}>{detection.indices.fdi.toFixed(3)}</div>
                </div>
                <div>
                  <div style={{ color: 'var(--text-muted)' }}>NDVI</div>
                  <div style={{ fontWeight: 600 }}>{detection.indices.ndvi.toFixed(2)}</div>
                </div>
                <div>
                  <div style={{ color: 'var(--text-muted)' }}>SAR VV</div>
                  <div style={{ fontWeight: 600 }}>{detection.indices.sarVvDb} dB</div>
                </div>
                <div>
                  <div style={{ color: 'var(--text-muted)' }}>SAR VH</div>
                  <div style={{ fontWeight: 600 }}>{detection.indices.sarVhDb} dB</div>
                </div>
              </div>
            </div>

            {/* Local Met-Ocean Conditions */}
            <div
              style={{
                background: 'rgba(14,27,46,0.55)',
                border: '1px solid var(--border-subtle)',
                borderRadius: 8,
                padding: '10px',
              }}
            >
              <div
                style={{
                  fontSize: 10.5,
                  fontWeight: 600,
                  color: 'var(--text-muted)',
                  textTransform: 'uppercase',
                  marginBottom: 8,
                }}
              >
                Met-Ocean Forcing (CMEMS / ERA5 / INCOIS)
              </div>
              <div
                className="mono"
                style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8, fontSize: 11 }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                  <Activity size={13} color="#38bdf8" />
                  <span>
                    {detection.metOcean.currentSpeedMs} m/s @ {detection.metOcean.currentDirDeg}°
                  </span>
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                  <Wind size={13} color="#94a9c9" />
                  <span>
                    {detection.metOcean.windSpeedMs} m/s @ {detection.metOcean.windDirDeg}°
                  </span>
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                  <Waves size={13} color="#818cf8" />
                  <span>Hs {detection.metOcean.waveHeightM} m</span>
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                  <Compass size={13} color="#2dd4bf" />
                  <span>SST {detection.metOcean.sstC} °C</span>
                </div>
              </div>
            </div>

            {/* Actions */}
            <div style={{ display: 'flex', gap: 8 }}>
              <button
                onClick={() => onSimulateDrift(detection.id)}
                style={{
                  flex: 1,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  gap: 6,
                  padding: '8px 10px',
                  borderRadius: 7,
                  border: '1px solid rgba(245, 158, 11, 0.45)',
                  background: 'rgba(245, 158, 11, 0.16)',
                  color: '#fbbf24',
                  fontSize: 12,
                  fontWeight: 600,
                  cursor: 'pointer',
                }}
              >
                <Navigation size={13} />
                OpenDrift Forecast
              </button>
              <button
                onClick={() =>
                  onAskCopilot(
                    `Analyze detection ${detection.id} (${detection.name}): explain why it is classified as ${detection.classification} and summarize its 72h coastal stranding risk.`
                  )
                }
                style={{
                  flex: 1,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  gap: 6,
                  padding: '8px 10px',
                  borderRadius: 7,
                  border: '1px solid rgba(56, 189, 248, 0.45)',
                  background: 'rgba(56, 189, 248, 0.16)',
                  color: '#38bdf8',
                  fontSize: 12,
                  fontWeight: 600,
                  cursor: 'pointer',
                }}
              >
                <Bot size={13} />
                Ask AI Analyst
              </button>
            </div>
          </>
        )}

        {hotspot && (
          <>
            <div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6 }}>
                <span
                  className="mono"
                  style={{
                    fontSize: 10.5,
                    fontWeight: 700,
                    padding: '2px 8px',
                    borderRadius: 5,
                    color: PRIORITY_META[hotspot.priority].color,
                    background: PRIORITY_META[hotspot.priority].bg,
                    border: `1px solid ${PRIORITY_META[hotspot.priority].color}55`,
                  }}
                >
                  {PRIORITY_META[hotspot.priority].label}
                </span>
                <span className="mono" style={{ fontSize: 11, fontWeight: 600 }}>
                  {Math.round(hotspot.strandingProbability * 100)}% Stranding Prob.
                </span>
              </div>
              <h3 style={{ margin: '0 0 4px', fontSize: 14.5, fontWeight: 600 }}>
                {hotspot.sectorName}
              </h3>
              <div className="mono" style={{ fontSize: 11, color: 'var(--text-secondary)' }}>
                {hotspot.stateOrRegion} · {formatCoords(hotspot.coordinates)}
              </div>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
              <div
                style={{
                  background: 'rgba(14,27,46,0.65)',
                  border: '1px solid var(--border-subtle)',
                  borderRadius: 8,
                  padding: '8px 10px',
                }}
              >
                <div style={{ fontSize: 10, color: 'var(--text-muted)' }}>ARRIVAL WINDOW</div>
                <div className="mono" style={{ fontSize: 14, fontWeight: 600, marginTop: 2 }}>
                  {hotspot.predictedArrivalWindow}
                </div>
                <div className="mono" style={{ fontSize: 10, color: 'var(--text-secondary)' }}>
                  Peak T+{hotspot.peakForecastHour}h
                </div>
              </div>
              <div
                style={{
                  background: 'rgba(14,27,46,0.65)',
                  border: '1px solid var(--border-subtle)',
                  borderRadius: 8,
                  padding: '8px 10px',
                }}
              >
                <div style={{ fontSize: 10, color: 'var(--text-muted)' }}>EST. BEACHED LOAD</div>
                <div className="mono" style={{ fontSize: 14, fontWeight: 600, marginTop: 2 }}>
                  {hotspot.estimatedLoadKgPerKm} kg/km
                </div>
                <div className="mono" style={{ fontSize: 10, color: 'var(--text-secondary)' }}>
                  {hotspot.coastlineLengthKm} km sector
                </div>
              </div>
            </div>

            {/* Sensitivity Tags */}
            <div>
              <div
                style={{
                  fontSize: 10.5,
                  fontWeight: 600,
                  color: 'var(--text-muted)',
                  textTransform: 'uppercase',
                  marginBottom: 6,
                }}
              >
                Coastal Sensitivity
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                {hotspot.sensitivityTags.map((tag) => (
                  <span
                    key={tag}
                    style={{
                      fontSize: 11,
                      padding: '3px 8px',
                      borderRadius: 5,
                      background: 'rgba(56, 189, 248, 0.1)',
                      border: '1px solid var(--border-subtle)',
                      color: 'var(--text-secondary)',
                    }}
                  >
                    {tag}
                  </span>
                ))}
              </div>
            </div>

            {/* Verification Workflow */}
            <div
              style={{
                background: 'rgba(14,27,46,0.55)',
                border: '1px solid var(--border-subtle)',
                borderRadius: 8,
                padding: '10px',
              }}
            >
              <div
                style={{
                  fontSize: 10.5,
                  fontWeight: 600,
                  color: 'var(--text-muted)',
                  textTransform: 'uppercase',
                  marginBottom: 8,
                  display: 'flex',
                  alignItems: 'center',
                  gap: 5,
                }}
              >
                <CheckCircle2 size={12} /> Field Verification Status
              </div>
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 5 }}>
                {(
                  [
                    'Pending Verification',
                    'Field Team Dispatched',
                    'Verified Plastic',
                    'Natural Debris',
                  ] as VerificationStatus[]
                ).map((st) => {
                  const active = hotspot.verificationStatus === st;
                  return (
                    <button
                      key={st}
                      onClick={() => onUpdateHotspotStatus(hotspot.id, st)}
                      style={{
                        padding: '6px 7px',
                        borderRadius: 6,
                        fontSize: 10.5,
                        fontWeight: active ? 600 : 500,
                        cursor: 'pointer',
                        border: active
                          ? '1px solid var(--accent-cyan)'
                          : '1px solid var(--border-subtle)',
                        background: active ? 'rgba(56,189,248,0.18)' : 'transparent',
                        color: active ? 'var(--text-primary)' : 'var(--text-secondary)',
                      }}
                    >
                      {st}
                    </button>
                  );
                })}
              </div>
            </div>

            {/* Recommended Action */}
            <div
              style={{
                background: 'rgba(239, 68, 68, 0.08)',
                border: '1px solid rgba(239, 68, 68, 0.25)',
                borderRadius: 8,
                padding: '10px',
                fontSize: 12,
                color: 'var(--text-primary)',
                lineHeight: 1.45,
              }}
            >
              <div
                style={{
                  fontSize: 10,
                  fontWeight: 700,
                  color: '#f87171',
                  textTransform: 'uppercase',
                  marginBottom: 4,
                }}
              >
                Recommended Dispatch Action
              </div>
              {hotspot.recommendedAction}
            </div>

            {/* Linked Detections */}
            <div>
              <div
                style={{
                  fontSize: 10.5,
                  fontWeight: 600,
                  color: 'var(--text-muted)',
                  textTransform: 'uppercase',
                  marginBottom: 6,
                }}
              >
                Source Offshore Detections
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                {hotspot.linkedDetectionIds.map((detId) => (
                  <button
                    key={detId}
                    onClick={() => onSelectDetectionById(detId)}
                    className="mono"
                    style={{
                      padding: '4px 9px',
                      borderRadius: 6,
                      border: '1px solid var(--border-medium)',
                      background: 'var(--bg-surface)',
                      color: 'var(--accent-cyan)',
                      fontSize: 11,
                      cursor: 'pointer',
                    }}
                  >
                    {detId} →
                  </button>
                ))}
              </div>
            </div>

            <button
              onClick={() =>
                onAskCopilot(
                  `Provide an operational cleanup & verification briefing for ${hotspot.sectorName} (${hotspot.id}) including stranding timing and linked offshore plumes.`
                )
              }
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                gap: 6,
                padding: '8px 10px',
                borderRadius: 7,
                border: '1px solid rgba(56, 189, 248, 0.45)',
                background: 'rgba(56, 189, 248, 0.16)',
                color: '#38bdf8',
                fontSize: 12,
                fontWeight: 600,
                cursor: 'pointer',
              }}
            >
              <Bot size={13} />
              Generate AI Field Briefing
            </button>
          </>
        )}
      </div>
    </aside>
  );
};
