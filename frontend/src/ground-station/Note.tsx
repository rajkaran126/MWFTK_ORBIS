import type { ReactNode } from "react";

/** Method / caveat text, folded away by default so the page leads with the visuals. */
export function Note({ children, label = "How this works" }: { children: ReactNode; label?: string }) {
  return <details className="note"><summary>ⓘ {label}</summary><div className="muted small">{children}</div></details>;
}
