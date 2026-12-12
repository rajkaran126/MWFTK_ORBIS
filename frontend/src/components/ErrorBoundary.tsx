import { Component, type ReactNode } from "react";

/** Contains render failures (e.g. WebGL) so the rest of the workspace keeps working. */
export class ErrorBoundary extends Component<{ fallback: (err: Error) => ReactNode; children: ReactNode }, { err: Error | null }> {
  state = { err: null as Error | null };
  static getDerivedStateFromError(err: Error) { return { err }; }
  componentDidCatch(err: Error) { console.error("[vyoma] render failure:", err); }
  render() { return this.state.err ? this.props.fallback(this.state.err) : this.props.children; }
}

export function webglAvailable(): boolean {
  try {
    const c = document.createElement("canvas");
    return !!(c.getContext("webgl2") || c.getContext("webgl"));
  } catch {
    return false;
  }
}
