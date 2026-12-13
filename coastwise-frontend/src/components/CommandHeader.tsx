import React, { useState } from 'react';
import {
  Activity,
  Bot,
  Compass,
  Menu,
  Navigation,
  Radio,
  Satellite,
  ShieldAlert,
  Waves,
  Wind,
  X,
} from 'lucide-react';
import type { BasinId, BasinRegion, OperationalMode } from '../types/coastwise';

interface CommandHeaderProps {
  basins: BasinRegion[];
  activeBasin: BasinRegion;
  onSelectBasin: (id: BasinId) => void;
  mode: OperationalMode;
  onChangeMode: (mode: OperationalMode) => void;
  copilotOpen: boolean;
  onToggleCopilot: () => void;
  plasticCount: number;
  criticalHotspotCount: number;
  forecastHour: number;
  backendStatus?: 'connected' | 'mock' | 'error';
  syntheticDetectionsCount?: number;
  realDetectionsCount?: number;
}

export const CommandHeader: React.FC<CommandHeaderProps> = ({
  basins,
  activeBasin,
  onSelectBasin,
  mode,
  onChangeMode,
  copilotOpen,
  onToggleCopilot,
  plasticCount,
  criticalHotspotCount,
  forecastHour,
  backendStatus = 'mock',
  syntheticDetectionsCount,
  realDetectionsCount,
}) => {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const modeButtons: { id: OperationalMode; label: string; icon: React.ReactNode }[] = [
    { id: 'surveillance', label: 'Surveillance', icon: <Satellite size={14} /> },
    { id: 'drift', label: 'Drift Forecast', icon: <Navigation size={14} /> },
    { id: 'coastal_risk', label: 'Coastal Risk', icon: <ShieldAlert size={14} /> },
  ];

  return (
    <header
      style={{
        height: 54,
        background: 'rgba(6, 13, 24, 0.92)',
        backdropFilter: 'blur(16px)',
        borderBottom: '1px solid var(--border-subtle)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        padding: '0 14px',
        gap: 12,
        zIndex: 30,
        position: 'relative',
      }}
    >
      {/* Left: Brand + Basin AOI */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 9 }}>
          <div
            style={{
              width: 30,
              height: 30,
              borderRadius: 8,
              background: 'linear-gradient(135deg, rgba(56,189,248,0.22), rgba(20,184,166,0.18))',
              border: '1px solid rgba(56,189,248,0.42)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              color: 'var(--accent-cyan)',
            }}
          >
            <Compass size={17} />
          </div>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
              <span
                style={{
                  fontWeight: 700,
                  fontSize: 14,
                  letterSpacing: '0.08em',
                  color: 'var(--text-primary)',
                }}
              >
                COASTWISE
              </span>
              <span
                className="mono"
                title={
                  syntheticDetectionsCount !== undefined
                    ? `DB Summary: ${syntheticDetectionsCount} synthetic demo, ${realDetectionsCount ?? 0} real`
                    : undefined
                }
                style={{
                  fontSize: 9.5,
                  padding: '1px 5px',
                  borderRadius: 4,
                  background:
                    backendStatus === 'error'
                      ? 'rgba(239, 68, 68, 0.18)'
                      : backendStatus === 'connected'
                        ? 'rgba(20, 184, 166, 0.16)'
                        : 'rgba(245, 158, 11, 0.16)',
                  color:
                    backendStatus === 'error'
                      ? '#f87171'
                      : backendStatus === 'connected'
                        ? '#2dd4bf'
                        : '#fbbf24',
                  border:
                    backendStatus === 'error'
                      ? '1px solid rgba(239, 68, 68, 0.38)'
                      : backendStatus === 'connected'
                        ? '1px solid rgba(45, 212, 191, 0.35)'
                        : '1px solid rgba(245, 158, 11, 0.35)',
                }}
              >
                {backendStatus === 'error'
                  ? 'API ERROR'
                  : backendStatus === 'connected'
                    ? 'POSTGIS LIVE'
                    : 'MOCK MODE'}
              </span>
            </div>
            <div className="cw-header-brand-sub" style={{ fontSize: 10, color: 'var(--text-muted)', letterSpacing: '0.03em' }}>
              Marine Debris &amp; Coastal Risk Intelligence
            </div>
          </div>
        </div>

        <div style={{ width: 1, height: 24, background: 'var(--border-subtle)' }} />

        <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
          <span style={{ fontSize: 10.5, color: 'var(--text-muted)', textTransform: 'uppercase' }}>
            AOI
          </span>
          <select
            aria-label="Select Marine Basin AOI"
            value={activeBasin.id}
            onChange={(e) => onSelectBasin(e.target.value as BasinId)}
            style={{
              background: 'var(--bg-surface)',
              color: 'var(--text-primary)',
              border: '1px solid var(--border-medium)',
              borderRadius: 6,
              padding: '4px 8px',
              fontSize: 12,
              fontWeight: 500,
              outline: 'none',
              cursor: 'pointer',
            }}
          >
            {basins.map((b) => (
              <option key={b.id} value={b.id} style={{ background: '#08111e' }}>
                {b.name}
              </option>
            ))}
          </select>
        </div>
      </div>

      {/* Center: Operational Mode Switcher */}
      <nav
        aria-label="Operational Modes"
        className="cw-header-modes"
        style={{
          display: 'flex',
          alignItems: 'center',
          background: 'rgba(11, 22, 39, 0.9)',
          border: '1px solid var(--border-subtle)',
          borderRadius: 8,
          padding: 3,
          gap: 3,
        }}
      >
        {modeButtons.map((btn) => {
          const active = mode === btn.id;
          return (
            <button
              key={btn.id}
              onClick={() => onChangeMode(btn.id)}
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 6,
                padding: '5px 11px',
                borderRadius: 6,
                border: 'none',
                cursor: 'pointer',
                fontSize: 12,
                fontWeight: active ? 600 : 500,
                background: active ? 'rgba(56, 189, 248, 0.18)' : 'transparent',
                color: active ? 'var(--accent-cyan)' : 'var(--text-secondary)',
                boxShadow: active ? 'inset 0 0 0 1px rgba(56, 189, 248, 0.35)' : 'none',
                transition: 'all 120ms ease',
              }}
            >
              {btn.icon}
              {btn.label}
            </button>
          );
        })}
      </nav>

      {/* Right: Telemetry Strip + Copilot Toggle */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
        <div
          className="mono cw-header-telemetry"
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 12,
            fontSize: 11,
            color: 'var(--text-secondary)',
            background: 'rgba(12, 23, 40, 0.75)',
            border: '1px solid var(--border-subtle)',
            borderRadius: 7,
            padding: '4px 10px',
          }}
        >
          <span title="Active Satellite Pass" style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
            <Radio size={12} color="#2dd4bf" />
            {activeBasin.activePass}
          </span>
          <span style={{ color: 'var(--border-medium)' }}>|</span>
          <span title="Mean Surface Current" style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
            <Activity size={12} color="#38bdf8" />
            {activeBasin.metOceanSummary.currentKnots.toFixed(2)} kt
          </span>
          <span title="ERA5 10m Wind" style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
            <Wind size={12} color="#94a9c9" />
            {activeBasin.metOceanSummary.windKnots.toFixed(1)} kt
          </span>
          <span title="INCOIS Significant Wave Height" style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
            <Waves size={12} color="#818cf8" />
            {activeBasin.metOceanSummary.waveHeightM.toFixed(1)} m
          </span>
          <span style={{ color: 'var(--border-medium)' }}>|</span>
          <span style={{ color: '#ff5a36', fontWeight: 600 }}>{plasticCount} Debris</span>
          <span style={{ color: '#ef4444', fontWeight: 600 }}>{criticalHotspotCount} P1</span>
          <span
            style={{
              color: forecastHour > 0 ? '#f59e0b' : '#38bdf8',
              fontWeight: 600,
            }}
          >
            {forecastHour === 0 ? 'T0' : forecastHour > 0 ? `T+${forecastHour}h` : `T${forecastHour}h`}
          </span>
        </div>

        <button
          onClick={onToggleCopilot}
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 6,
            padding: '6px 11px',
            borderRadius: 7,
            border: copilotOpen
              ? '1px solid rgba(56, 189, 248, 0.55)'
              : '1px solid var(--border-medium)',
            background: copilotOpen
              ? 'linear-gradient(135deg, rgba(56,189,248,0.22), rgba(20,184,166,0.18))'
              : 'var(--bg-surface)',
            color: copilotOpen ? '#e6f1ff' : 'var(--text-secondary)',
            fontSize: 12,
            fontWeight: 600,
            cursor: 'pointer',
          }}
        >
          <Bot size={14} color="var(--accent-cyan)" />
          AI Analyst
        </button>

        <button
          className="cw-header-mobile-toggle"
          onClick={() => setMobileMenuOpen((o) => !o)}
          aria-label="Toggle Navigation Menu"
          style={{
            alignItems: 'center',
            justifyContent: 'center',
            width: 32,
            height: 32,
            borderRadius: 7,
            border: '1px solid var(--border-medium)',
            background: 'var(--bg-surface)',
            color: 'var(--text-primary)',
            cursor: 'pointer',
          }}
        >
          {mobileMenuOpen ? <X size={16} /> : <Menu size={16} />}
        </button>
      </div>

      {mobileMenuOpen && (
        <div
          style={{
            position: 'absolute',
            top: 54,
            left: 0,
            right: 0,
            background: 'rgba(6, 13, 24, 0.97)',
            backdropFilter: 'blur(16px)',
            borderBottom: '1px solid var(--border-medium)',
            padding: '10px 14px',
            display: 'flex',
            flexDirection: 'column',
            gap: 10,
            zIndex: 40,
          }}
        >
          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
            {modeButtons.map((btn) => {
              const active = mode === btn.id;
              return (
                <button
                  key={btn.id}
                  onClick={() => {
                    onChangeMode(btn.id);
                    setMobileMenuOpen(false);
                  }}
                  style={{
                    flex: 1,
                    minWidth: 100,
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    gap: 6,
                    padding: '7px 10px',
                    borderRadius: 6,
                    border: active
                      ? '1px solid rgba(56, 189, 248, 0.45)'
                      : '1px solid var(--border-subtle)',
                    background: active ? 'rgba(56, 189, 248, 0.18)' : 'var(--bg-surface)',
                    color: active ? 'var(--accent-cyan)' : 'var(--text-secondary)',
                    fontSize: 12,
                    fontWeight: 600,
                    cursor: 'pointer',
                  }}
                >
                  {btn.icon}
                  {btn.label}
                </button>
              );
            })}
          </div>
          <div
            className="mono"
            style={{
              display: 'flex',
              flexWrap: 'wrap',
              gap: 10,
              fontSize: 11,
              color: 'var(--text-secondary)',
            }}
          >
            <span>{activeBasin.activePass}</span>
            <span>{activeBasin.metOceanSummary.currentKnots.toFixed(2)} kt curr</span>
            <span>{activeBasin.metOceanSummary.windKnots.toFixed(1)} kt wind</span>
            <span style={{ color: '#ff5a36' }}>{plasticCount} Debris</span>
            <span style={{ color: '#ef4444' }}>{criticalHotspotCount} P1</span>
          </div>
        </div>
      )}
    </header>
  );
};
