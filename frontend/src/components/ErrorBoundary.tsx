import { Component, type ReactNode } from "react";

/** Contains render failures (e.g. WebGL) so the rest of the workspace keeps working. */
export class ErrorBoundary extends Component<{ fallback: (err: Error) => ReactNode; children: ReactNode }, { err: Error | null }> {
  state = { err: null as Error | null };
  static getDerivedStateFromError(err: Error) { return { err }; }
  componentDidCatch(err: Error) { console.error("[orbis] render failure:", err); }
  render() { return this.state.err ? this.props.fallback(this.state.err) : this.props.children; }
}

/** A crash in one panel shows a short notice instead of blanking the whole site. resetKey (e.g. the page path) clears it. */
export function Guard({ name, resetKey, children }: { name: string; resetKey?: string; children: ReactNode }) {
  return (
    <ErrorBoundary key={resetKey} fallback={(e) => (
      <div className="gs-panel guard" role="alert">
        <b>{name} hit an error and was stopped</b> so the rest of ORBIS keeps working.
        <p className="muted small mono">{e.message}</p>
        <button className="btn" onClick={() => location.reload()}>Reload page</button>
      </div>)}>
      {children}
    </ErrorBoundary>
  );
}

export function webglAvailable(): boolean {
  try {
    const c = document.createElement("canvas");
    return !!(c.getContext("webgl2") || c.getContext("webgl"));
  } catch {
    return false;
  }
}
