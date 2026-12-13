import React from 'react';
import { Loader2, Pause, Play, SkipBack, SkipForward, Sliders, X } from 'lucide-react';
import { FORECAST_HOURS } from '../utils/forecastConfig';

interface TimelineScrubberProps {
  forecastHour: number;
  onChangeForecastHour: (hour: number) => void;
  isPlaying: boolean;
  onTogglePlay: () => void;
  windageFactor?: number;
  onChangeWindage?: (val: number) => void;
  stokesDriftEnabled?: boolean;
  onToggleStokes?: () => void;
  isSimulatingDrift?: boolean;
  isolatedDetectionId?: string | null;
  onClearIsolation?: () => void;
}

export const TimelineScrubber: React.FC<TimelineScrubberProps> = ({
  forecastHour,
  onChangeForecastHour,
  isPlaying,
  onTogglePlay,
  windageFactor = 0.015,
  onChangeWindage,
  stokesDriftEnabled = true,
  onToggleStokes,
  isSimulatingDrift = false,
  isolatedDetectionId = null,
  onClearIsolation,
}) => {
  const currentIdx = FORECAST_HOURS.indexOf(forecastHour as (typeof FORECAST_HOURS)[number]);

  const handleStep = (delta: number) => {
    const nextIdx = Math.max(0, Math.min(FORECAST_HOURS.length - 1, currentIdx + delta));
    onChangeForecastHour(FORECAST_HOURS[nextIdx]);
  };

  return (
    <div
      style={{
        position: 'absolute',
        bottom: 12,
        left: 12,
        right: 12,
        height: 54,
        zIndex: 25,
        background: 'var(--bg-panel)',
        backdropFilter: 'blur(16px)',
        border: '1px solid var(--border-subtle)',
        borderRadius: 'var(--radius-lg)',
        boxShadow: 'var(--shadow-hud)',
        display: 'flex',
        alignItems: 'center',
        padding: '0 14px',
        gap: 16,
      }}
    >
      {/* Playback Controls */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
        <button
          onClick={() => handleStep(-1)}
          disabled={currentIdx <= 0}
          title="Previous Step"
          style={{
            width: 28,
            height: 28,
            borderRadius: 6,
            border: '1px solid var(--border-subtle)',
            background: 'var(--bg-surface)',
            color: currentIdx <= 0 ? 'var(--text-muted)' : 'var(--text-primary)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            cursor: currentIdx <= 0 ? 'not-allowed' : 'pointer',
          }}
        >
          <SkipBack size={13} />
        </button>

        <button
          onClick={onTogglePlay}
          title={isPlaying ? 'Pause OpenDrift Playback' : 'Play OpenDrift Forecast'}
          style={{
            width: 32,
            height: 32,
            borderRadius: 7,
            border: '1px solid rgba(56, 189, 248, 0.45)',
            background: isPlaying ? 'rgba(245, 158, 11, 0.2)' : 'rgba(56, 189, 248, 0.18)',
            color: isPlaying ? '#fbbf24' : 'var(--accent-cyan)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            cursor: 'pointer',
          }}
        >
          {isPlaying ? <Pause size={14} /> : <Play size={14} />}
        </button>

        <button
          onClick={() => handleStep(1)}
          disabled={currentIdx >= FORECAST_HOURS.length - 1}
          title="Next Step"
          style={{
            width: 28,
            height: 28,
            borderRadius: 6,
            border: '1px solid var(--border-subtle)',
            background: 'var(--bg-surface)',
            color:
              currentIdx >= FORECAST_HOURS.length - 1
                ? 'var(--text-muted)'
                : 'var(--text-primary)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            cursor: currentIdx >= FORECAST_HOURS.length - 1 ? 'not-allowed' : 'pointer',
          }}
        >
          <SkipForward size={13} />
        </button>
      </div>

      {/* Timeline Track */}
      <div style={{ flex: 1, display: 'flex', alignItems: 'center', gap: 4 }}>
        {FORECAST_HOURS.map((hr) => {
          const active = hr === forecastHour;
          const isObs = hr === 0;
          const isForecast = hr > 0;
          const label = isObs ? 'T0 OBS' : isForecast ? `+${hr}h` : `${hr}h`;
          return (
            <button
              key={hr}
              onClick={() => onChangeForecastHour(hr)}
              className="mono"
              style={{
                flex: 1,
                padding: '6px 4px',
                borderRadius: 6,
                border: active
                  ? `1px solid ${isForecast ? '#f59e0b' : '#38bdf8'}`
                  : '1px solid transparent',
                background: active
                  ? isForecast
                    ? 'rgba(245, 158, 11, 0.18)'
                    : 'rgba(56, 189, 248, 0.18)'
                  : 'rgba(14, 27, 46, 0.45)',
                color: active
                  ? isForecast
                    ? '#fbbf24'
                    : '#38bdf8'
                  : isObs
                    ? 'var(--text-primary)'
                    : 'var(--text-secondary)',
                fontSize: 11,
                fontWeight: active || isObs ? 600 : 400,
                cursor: 'pointer',
                transition: 'all 100ms ease',
              }}
            >
              {label}
            </button>
          );
        })}
      </div>

      {/* OpenDrift Parameters Pill */}
      <div
        className="mono cw-timeline-params"
        title="Mock simulation parameters for displayed OpenDrift run"
        style={{
          alignItems: 'center',
          gap: 7,
          fontSize: 10.5,
          color: 'var(--text-secondary)',
          background: 'rgba(11, 22, 39, 0.85)',
          border: '1px solid var(--border-subtle)',
          borderRadius: 7,
          padding: '4px 9px',
          flexShrink: 0,
        }}
      >
        {isSimulatingDrift ? (
          <Loader2 size={12} color="#fbbf24" className="cw-spin" />
        ) : (
          <Sliders size={12} color="#fbbf24" />
        )}
        <span>{isSimulatingDrift ? 'Simulating…' : 'PlastDrift (Mock)'}</span>
        <span style={{ color: 'var(--border-medium)' }}>|</span>
        <label style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
          <span>Wind</span>
          <select
            aria-label="OpenDrift Windage Factor"
            value={windageFactor}
            onChange={(e) => onChangeWindage?.(parseFloat(e.target.value))}
            disabled={!onChangeWindage}
            style={{
              background: 'rgba(14,27,46,0.9)',
              color: 'var(--text-primary)',
              border: '1px solid var(--border-subtle)',
              borderRadius: 4,
              padding: '1px 4px',
              fontSize: 10,
              fontFamily: 'inherit',
              cursor: onChangeWindage ? 'pointer' : 'default',
            }}
          >
            <option value={0.01}>1.0%</option>
            <option value={0.015}>1.5%</option>
            <option value={0.025}>2.5%</option>
          </select>
        </label>
        <span style={{ color: 'var(--border-medium)' }}>|</span>
        <button
          type="button"
          onClick={onToggleStokes}
          disabled={!onToggleStokes}
          style={{
            background: stokesDriftEnabled ? 'rgba(45, 212, 191, 0.14)' : 'transparent',
            border: '1px solid rgba(45, 212, 191, 0.3)',
            borderRadius: 4,
            padding: '1px 6px',
            color: stokesDriftEnabled ? '#2dd4bf' : 'var(--text-muted)',
            fontSize: 10,
            fontFamily: 'inherit',
            cursor: onToggleStokes ? 'pointer' : 'default',
          }}
        >
          Stokes {stokesDriftEnabled ? 'ON' : 'OFF'}
        </button>
        {isolatedDetectionId && onClearIsolation && (
          <>
            <span style={{ color: 'var(--border-medium)' }}>|</span>
            <button
              type="button"
              onClick={onClearIsolation}
              title="Show all basin plumes"
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 3,
                background: 'rgba(245, 158, 11, 0.16)',
                border: '1px solid rgba(245, 158, 11, 0.4)',
                borderRadius: 4,
                padding: '1px 6px',
                color: '#fbbf24',
                fontSize: 10,
                fontFamily: 'inherit',
                cursor: 'pointer',
              }}
            >
              {isolatedDetectionId}
              <X size={10} />
            </button>
          </>
        )}
      </div>
    </div>
  );
};
