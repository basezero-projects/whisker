import React from "react";

interface Props {
  children: React.ReactNode;
}

interface State {
  error: Error | null;
}

export class ErrorBoundary extends React.Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: React.ErrorInfo): void {
    console.error("Unhandled UI error:", error, info.componentStack);
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div className="flex h-full min-h-screen items-center justify-center bg-bg-base p-6 text-fg">
        <div className="w-full max-w-md space-y-4 rounded-lg border border-border-hairline bg-bg-elevated p-6">
          <div className="space-y-1">
            <h1 className="text-[16px] font-semibold text-fg-brightest">
              Something went wrong
            </h1>
            <p className="text-[13px] text-fg-muted">
              Whisker ran into an unexpected interface error. Reload the window to continue.
            </p>
          </div>
          {this.state.error.message && (
            <pre className="m-0 max-h-40 overflow-auto whitespace-pre-wrap rounded-md border border-danger/30 bg-bg-elevated-2 p-3 font-mono text-[11px] text-danger">
              {this.state.error.message}
            </pre>
          )}
          <div className="flex justify-end">
            <button
              type="button"
              onClick={() => window.location.reload()}
              className="inline-flex h-9 items-center justify-center rounded-md bg-fg-brightest px-4 text-[13px] font-semibold text-[#0a0a0a] hover:bg-fg-muted"
            >
              Reload
            </button>
          </div>
        </div>
      </div>
    );
  }
}
