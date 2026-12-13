import React, { useState } from 'react';
import {
  AlertCircle,
  BookOpen,
  Bot,
  ChevronDown,
  ChevronUp,
  Cpu,
  Loader2,
  Navigation,
  RotateCcw,
  Send,
  Sparkles,
  X,
} from 'lucide-react';
import type {
  BasinRegion,
  ChatMessage,
  CoastalHotspot,
  DetectionFeature,
  MapSyncAction,
} from '../types/coastwise';

interface CopilotDrawerProps {
  open: boolean;
  onClose: () => void;
  messages: ChatMessage[];
  onSendMessage: (text: string) => void;
  onExecuteAction: (action: MapSyncAction) => void;
  activeBasin: BasinRegion;
  selectedDetection: DetectionFeature | null;
  selectedHotspot: CoastalHotspot | null;
  forecastHour: number;
  hasInspectorOpen: boolean;
  isLoading?: boolean;
  error?: string | null;
  onRetry?: () => void;
}

const QUICK_PROMPTS = [
  'Which P1 coastal sectors face stranding in the next 48h?',
  'Explain how FDI & NDVI separate plastic from Sargassum here.',
  'Summarize current + wind forcing for active Bay of Bengal plumes.',
];

export const CopilotDrawer: React.FC<CopilotDrawerProps> = ({
  open,
  onClose,
  messages,
  onSendMessage,
  onExecuteAction,
  activeBasin,
  selectedDetection,
  selectedHotspot,
  forecastHour,
  hasInspectorOpen,
  isLoading = false,
  error = null,
  onRetry,
}) => {
  const [input, setInput] = useState('');
  const [expandedTools, setExpandedTools] = useState<Record<string, boolean>>({});

  if (!open) return null;

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = input.trim();
    if (!trimmed) return;
    onSendMessage(trimmed);
    setInput('');
  };

  return (
    <aside
      className="cw-right-copilot"
      style={{
        position: 'absolute',
        top: 12,
        right: hasInspectorOpen ? 372 : 12,
        bottom: 76,
        zIndex: 22,
        background: 'var(--bg-panel)',
        backdropFilter: 'blur(18px)',
        border: '1px solid var(--border-medium)',
        borderRadius: 'var(--radius-lg)',
        boxShadow: 'var(--shadow-hud)',
        display: 'flex',
        flexDirection: 'column',
        overflow: 'hidden',
        transition: 'right 180ms ease',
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
          background: 'rgba(10, 22, 38, 0.7)',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <Bot size={16} color="var(--accent-cyan)" />
          <div>
            <div style={{ fontSize: 12.5, fontWeight: 600 }}>COASTWISE AI Analyst</div>
            <div className="mono" style={{ fontSize: 9.5, color: '#2dd4bf' }}>
              RAG + MCP GROUNDED · POSTGIS + OPENDRIFT
            </div>
          </div>
        </div>
        <button
          onClick={onClose}
          title="Close AI Analyst"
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

      {/* Active Situation Context Chips */}
      <div
        className="mono"
        style={{
          padding: '7px 12px',
          borderBottom: '1px solid var(--border-subtle)',
          display: 'flex',
          flexWrap: 'wrap',
          gap: 5,
          fontSize: 10,
          background: 'rgba(6, 13, 24, 0.55)',
        }}
      >
        <span
          style={{
            padding: '2px 7px',
            borderRadius: 4,
            background: 'rgba(56, 189, 248, 0.12)',
            color: 'var(--accent-cyan)',
            border: '1px solid rgba(56, 189, 248, 0.25)',
          }}
        >
          AOI: {activeBasin.id}
        </span>
        <span
          style={{
            padding: '2px 7px',
            borderRadius: 4,
            background: 'rgba(245, 158, 11, 0.12)',
            color: '#fbbf24',
            border: '1px solid rgba(245, 158, 11, 0.25)',
          }}
        >
          Horizon: {forecastHour >= 0 ? `T+${forecastHour}h` : `T${forecastHour}h`}
        </span>
        {selectedDetection && (
          <span
            style={{
              padding: '2px 7px',
              borderRadius: 4,
              background: 'rgba(255, 90, 54, 0.15)',
              color: '#ff7a59',
              border: '1px solid rgba(255, 90, 54, 0.3)',
            }}
          >
            Focus: {selectedDetection.id}
          </span>
        )}
        {selectedHotspot && (
          <span
            style={{
              padding: '2px 7px',
              borderRadius: 4,
              background: 'rgba(239, 68, 68, 0.15)',
              color: '#f87171',
              border: '1px solid rgba(239, 68, 68, 0.3)',
            }}
          >
            Sector: {selectedHotspot.id}
          </span>
        )}
      </div>

      {/* Messages */}
      <div
        style={{
          flex: 1,
          overflowY: 'auto',
          padding: '12px',
          display: 'flex',
          flexDirection: 'column',
          gap: 12,
        }}
      >
        {messages.map((msg) => {
          const isUser = msg.role === 'user';
          const toolsOpen = !!expandedTools[msg.id];
          return (
            <div
              key={msg.id}
              style={{
                display: 'flex',
                flexDirection: 'column',
                alignItems: isUser ? 'flex-end' : 'flex-start',
                gap: 6,
              }}
            >
              <div
                style={{
                  maxWidth: '94%',
                  padding: '9px 11px',
                  borderRadius: 10,
                  background: isUser
                    ? 'rgba(56, 189, 248, 0.18)'
                    : 'rgba(14, 27, 46, 0.85)',
                  border: isUser
                    ? '1px solid rgba(56, 189, 248, 0.35)'
                    : '1px solid var(--border-subtle)',
                  fontSize: 12.2,
                  lineHeight: 1.5,
                  color: 'var(--text-primary)',
                }}
              >
                {msg.content}

                {/* MCP Tool Calls Traceability */}
                {msg.mcpCalls && msg.mcpCalls.length > 0 && (
                  <div style={{ marginTop: 8, paddingTop: 7, borderTop: '1px solid var(--border-subtle)' }}>
                    <button
                      onClick={() =>
                        setExpandedTools((prev) => ({ ...prev, [msg.id]: !prev[msg.id] }))
                      }
                      className="mono"
                      style={{
                        background: 'transparent',
                        border: 'none',
                        padding: 0,
                        color: '#2dd4bf',
                        fontSize: 10,
                        display: 'flex',
                        alignItems: 'center',
                        gap: 5,
                        cursor: 'pointer',
                      }}
                    >
                      <Cpu size={11} />
                      {msg.mcpCalls.length} MCP tool calls executed
                      {toolsOpen ? <ChevronUp size={11} /> : <ChevronDown size={11} />}
                    </button>

                    {toolsOpen && (
                      <div style={{ display: 'flex', flexDirection: 'column', gap: 4, marginTop: 6 }}>
                        {msg.mcpCalls.map((call, idx) => (
                          <div
                            key={idx}
                            className="mono"
                            style={{
                              fontSize: 9.8,
                              padding: '5px 7px',
                              borderRadius: 5,
                              background: 'rgba(4, 9, 17, 0.7)',
                              border: '1px solid var(--border-subtle)',
                              color: 'var(--text-secondary)',
                            }}
                          >
                            <div style={{ color: 'var(--accent-cyan)', fontWeight: 600 }}>
                              {call.server}.{call.tool}()
                            </div>
                            <div>{call.querySummary}</div>
                            <div style={{ color: 'var(--text-muted)' }}>
                              {call.recordCount} records · {call.latencyMs} ms
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}

                {/* Scientific Citations */}
                {msg.citations && msg.citations.length > 0 && (
                  <div style={{ marginTop: 7, display: 'flex', flexDirection: 'column', gap: 4 }}>
                    {msg.citations.map((cit) => (
                      <div
                        key={cit.id}
                        style={{
                          fontSize: 10.5,
                          padding: '5px 7px',
                          borderRadius: 6,
                          background: 'rgba(56, 189, 248, 0.06)',
                          border: '1px solid rgba(56, 189, 248, 0.16)',
                          color: 'var(--text-secondary)',
                        }}
                      >
                        <div style={{ display: 'flex', alignItems: 'center', gap: 4, color: 'var(--text-primary)', fontWeight: 500 }}>
                          <BookOpen size={10} color="var(--accent-cyan)" />
                          {cit.source} ({cit.year})
                        </div>
                        <div style={{ fontSize: 10, color: 'var(--text-muted)', marginTop: 1 }}>
                          {cit.title}
                        </div>
                      </div>
                    ))}
                  </div>
                )}

                {/* Map-Sync Actions */}
                {msg.actions && msg.actions.length > 0 && (
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 5, marginTop: 8 }}>
                    {msg.actions.map((act, idx) => (
                      <button
                        key={idx}
                        onClick={() => onExecuteAction(act)}
                        style={{
                          display: 'flex',
                          alignItems: 'center',
                          gap: 4,
                          padding: '4px 8px',
                          borderRadius: 5,
                          border: '1px solid var(--border-medium)',
                          background: 'rgba(56, 189, 248, 0.14)',
                          color: 'var(--accent-cyan)',
                          fontSize: 10.5,
                          fontWeight: 600,
                          cursor: 'pointer',
                        }}
                      >
                        <Navigation size={10} />
                        {act.label}
                      </button>
                    ))}
                  </div>
                )}
              </div>
              <span className="mono" style={{ fontSize: 9.5, color: 'var(--text-muted)' }}>
                {msg.timestamp}
              </span>
            </div>
          );
        })}

        {isLoading && (
          <div
            className="mono"
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 8,
              padding: '9px 11px',
              borderRadius: 10,
              background: 'rgba(14, 27, 46, 0.7)',
              border: '1px solid var(--border-subtle)',
              fontSize: 11,
              color: 'var(--accent-cyan)',
            }}
          >
            <Loader2 size={13} className="cw-spin" />
            Querying local mock spatial catalog &amp; RAG evidence…
          </div>
        )}

        {error && (
          <div
            style={{
              padding: '9px 11px',
              borderRadius: 10,
              background: 'rgba(239, 68, 68, 0.12)',
              border: '1px solid rgba(239, 68, 68, 0.35)',
              fontSize: 11.5,
              color: '#fca5a5',
              display: 'flex',
              flexDirection: 'column',
              gap: 7,
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontWeight: 600 }}>
              <AlertCircle size={13} color="#ef4444" />
              {error}
            </div>
            {onRetry && (
              <button
                onClick={onRetry}
                style={{
                  alignSelf: 'flex-start',
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 5,
                  padding: '4px 9px',
                  borderRadius: 5,
                  border: '1px solid rgba(239, 68, 68, 0.45)',
                  background: 'rgba(239, 68, 68, 0.18)',
                  color: '#fecaca',
                  fontSize: 10.5,
                  fontWeight: 600,
                  cursor: 'pointer',
                }}
              >
                <RotateCcw size={11} />
                Retry Query
              </button>
            )}
          </div>
        )}
      </div>

      {/* Quick Prompts */}
      <div
        style={{
          padding: '6px 12px',
          borderTop: '1px solid var(--border-subtle)',
          display: 'flex',
          gap: 6,
          overflowX: 'auto',
        }}
      >
        {QUICK_PROMPTS.map((q) => (
          <button
            key={q}
            onClick={() => onSendMessage(q)}
            style={{
              flexShrink: 0,
              display: 'flex',
              alignItems: 'center',
              gap: 4,
              padding: '4px 8px',
              borderRadius: 99,
              border: '1px solid var(--border-subtle)',
              background: 'rgba(14, 27, 46, 0.7)',
              color: 'var(--text-secondary)',
              fontSize: 10.5,
              cursor: 'pointer',
            }}
          >
            <Sparkles size={10} color="var(--accent-cyan)" />
            {q.length > 38 ? `${q.slice(0, 38)}…` : q}
          </button>
        ))}
      </div>

      {/* Input */}
      <form
        onSubmit={handleSubmit}
        style={{
          padding: '10px 12px',
          borderTop: '1px solid var(--border-subtle)',
          display: 'flex',
          gap: 8,
          background: 'rgba(6, 13, 24, 0.75)',
        }}
      >
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Ask about detections, drift runs, or coastal risk..."
          style={{
            flex: 1,
            background: 'var(--bg-surface)',
            border: '1px solid var(--border-medium)',
            borderRadius: 7,
            padding: '7px 10px',
            color: 'var(--text-primary)',
            fontSize: 12,
            outline: 'none',
          }}
        />
        <button
          type="submit"
          aria-label="Send query"
          style={{
            padding: '0 12px',
            borderRadius: 7,
            border: 'none',
            background: 'var(--accent-cyan)',
            color: '#040911',
            fontWeight: 600,
            cursor: 'pointer',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
          }}
        >
          <Send size={14} />
        </button>
      </form>
    </aside>
  );
};
