import React from 'react';
import { AlertTriangle, RotateCcw } from 'lucide-react';

interface ErrorBoundaryState {
  hasError: boolean;
  errorMessage: string;
}

export class ErrorBoundary extends React.Component<
  { children: React.ReactNode },
  ErrorBoundaryState
> {
  constructor(props: { children: React.ReactNode }) {
    super(props);
    this.state = { hasError: false, errorMessage: '' };
  }

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return {
      hasError: true,
      errorMessage: error.message || 'Unexpected rendering error in command center.',
    };
  }

  handleReload = () => {
    window.location.reload();
  };

  render() {
    if (this.state.hasError) {
      return (
        <div
          style={{
            width: '100vw',
            height: '100vh',
            background: '#040911',
            color: '#e6f1ff',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            padding: 24,
            fontFamily: 'var(--font-sans)',
          }}
        >
          <div
            style={{
              maxWidth: 460,
              width: '100%',
              background: 'rgba(8, 17, 30, 0.95)',
              border: '1px solid rgba(239, 68, 68, 0.45)',
              borderRadius: 12,
              padding: 24,
              boxShadow: '0 16px 40px rgba(0, 0, 0, 0.7)',
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 12 }}>
              <AlertTriangle size={22} color="#ef4444" />
              <h2 style={{ margin: 0, fontSize: 16, fontWeight: 600 }}>
                Command Center Runtime Error
              </h2>
            </div>
            <p style={{ margin: '0 0 14px', fontSize: 13, color: '#94a9c9', lineHeight: 1.5 }}>
              A rendering exception interrupted the workspace. Your spatial session can be
              restored by reloading the application.
            </p>
            <div
              className="mono"
              style={{
                fontSize: 11,
                padding: '10px 12px',
                borderRadius: 8,
                background: 'rgba(4, 9, 17, 0.85)',
                border: '1px solid rgba(56, 189, 248, 0.16)',
                color: '#f87171',
                marginBottom: 16,
                wordBreak: 'break-word',
              }}
            >
              {this.state.errorMessage}
            </div>
            <button
              onClick={this.handleReload}
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 7,
                padding: '8px 14px',
                borderRadius: 7,
                border: '1px solid rgba(56, 189, 248, 0.45)',
                background: 'rgba(56, 189, 248, 0.18)',
                color: '#38bdf8',
                fontSize: 12.5,
                fontWeight: 600,
                cursor: 'pointer',
              }}
            >
              <RotateCcw size={14} />
              Reload Command Center
            </button>
          </div>
        </div>
      );
    }

    return this.props.children;
  }
}
