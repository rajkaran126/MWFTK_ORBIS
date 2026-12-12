import { useEffect, useState } from "react";

export interface Readiness { ready: boolean; components: Record<string, { status: string; detail: string | null }> }

/** Polls /api/ready (genuine server component status). null = not yet known, "error" = unreachable. */
export function useReadiness(intervalMs = 10000): Readiness | "error" | null {
  const [r, setR] = useState<Readiness | "error" | null>(null);
  useEffect(() => {
    let alive = true;
    const load = () =>
      fetch("/api/ready").then((x) => x.json()).then((b) => alive && setR(b)).catch(() => alive && setR("error"));
    load();
    const id = setInterval(load, intervalMs);
    return () => { alive = false; clearInterval(id); };
  }, [intervalMs]);
  return r;
}
