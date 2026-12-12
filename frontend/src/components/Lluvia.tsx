// LLUVIA: ORBIS's assistant on the Ground Station (Gemini function calling, run on the server; the key never
// reaches the browser). Shows which tools produced the answer. LLUVIA cannot authorise or execute manoeuvres.
import { useEffect, useRef, useState } from "react";
import { deviceKey } from "../providers/MissionProvider";
import "./lluvia.css";

interface Msg { role: "user" | "model"; text: string; trace?: { tool: string; ok: boolean }[]; error?: boolean; typing?: boolean }
interface Status { agent: string; available: boolean; model: string | null; reason: string | null }

const SUGGESTIONS = [
  "How do I use this website?",
  "What does each page in the left menu do?",
  "Which debris conjunction is most dangerous right now?",
  "Which objects are nearest to the ISS right now?",
  "Closest approach between HST, COSMOS 1975 and COSMOS 1536 in the next 24 h?",
  "How fresh is the catalogue?",
  "Track the Hubble Space Telescope",
];

const reducedMotion = () => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;

/** Shows the answer word by word behind a blinking cursor; about 20 words a second, at most about 8 s. */
function Typewriter({ text, onTick, onDone }: { text: string; onTick: () => void; onDone: () => void }) {
  const words = text.split(/(\s+)/); // keeps the spaces and line breaks
  const [n, setN] = useState(0);
  useEffect(() => {
    if (reducedMotion()) { setN(words.length); onDone(); return; }
    // about 20 words a second; very long answers speed up so typing never takes more than about 8 s
    const step = 2 * Math.max(1, Math.ceil(words.length / 2 / 180)); // tokens per tick (a word and its space = 2)
    const id = setInterval(() => setN((k) => {
      const next = Math.min(words.length, k + step);
      if (next >= words.length) { clearInterval(id); onDone(); }
      return next;
    }), 45);
    return () => clearInterval(id);
  }, [text]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { onTick(); }, [n]); // eslint-disable-line react-hooks/exhaustive-deps
  return <div>{words.slice(0, n).join("")}<span className="lluvia-cursor" aria-hidden="true" /></div>;
}

export function LluviaPanel() {
  const [open, setOpen] = useState(false);
  const [status, setStatus] = useState<Status | null>(null);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (open && !status) fetch("/api/agent/status").then((r) => r.json()).then(setStatus).catch(() => setStatus(null));
  }, [open, status]);
  // braces: newer Chrome returns a Promise from scrollIntoView, and a returned value is taken as the clean-up function
  useEffect(() => { end.current?.scrollIntoView?.({ block: "end" }); }, [msgs, busy]);

  const ask = async (q: string) => {
    const text = q.trim();
    if (!text || busy) return;
    const history: Msg[] = [...msgs.filter((m) => !m.error), { role: "user", text }];
    setMsgs((m) => [...m, { role: "user", text }]);
    setInput(""); setBusy(true);
    try {
      const r = await fetch("/api/agent/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Device-Token": localStorage.getItem(deviceKey("ground_station")) ?? "" },
        body: JSON.stringify({ messages: history.map(({ role, text }) => ({ role, text })) }),
      });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(j.detail ?? `HTTP ${r.status}`);
      setMsgs((m) => [...m, { role: "model", text: j.reply, trace: j.trace, typing: true }]);
    } catch (e) {
      setMsgs((m) => [...m, { role: "model", text: (e as Error).message, error: true }]);
    } finally { setBusy(false); }
  };

  return (
    <>
      <button className={`lluvia-fab${open ? " on" : ""}`} onClick={() => setOpen((o) => !o)} aria-expanded={open} aria-label="LLUVIA assistant">
        LLUVIA
      </button>
      {open && (
        <aside className="lluvia" aria-label="LLUVIA assistant">
          <header>
            <b>LLUVIA</b>
            <span className={`lluvia-state ${status?.available ? "ok" : "off"}`}>
              {status == null ? "…" : status.available ? `online · ${status.model}` : "unavailable"}
            </span>
            <button onClick={() => setOpen(false)} aria-label="Close">×</button>
          </header>
          <div className="lluvia-log">
            {status && !status.available && <p className="lluvia-note">LLUVIA is unavailable: {status.reason}. Add the key to the server's .env and restart.</p>}
            {msgs.length === 0 && status?.available && (
              <div className="lluvia-sugg">
                {SUGGESTIONS.map((s) => <button key={s} onClick={() => void ask(s)}>{s}</button>)}
              </div>
            )}
            {msgs.map((m, i) => (
              <div key={i} className={`lluvia-msg ${m.role}${m.error ? " err" : ""}`}>
                {m.typing
                  ? <Typewriter text={m.text} onTick={() => { end.current?.scrollIntoView?.({ block: "end" }); }}
                      onDone={() => setMsgs((all) => all.map((x, k) => (k === i ? { ...x, typing: false } : x)))} />
                  : <div>{m.text}</div>}
                {!m.typing && m.trace && m.trace.length > 0 && (
                  <div className="lluvia-trace">{m.trace.map((t, k) => <span key={k} className={t.ok ? "" : "bad"}>{t.ok ? "✓" : "✗"} {t.tool}</span>)}</div>
                )}
              </div>
            ))}
            {busy && <div className="lluvia-msg model muted lluvia-thinking">thinking<i>.</i><i>.</i><i>.</i></div>}
            <div ref={end} />
          </div>
          <form onSubmit={(e) => { e.preventDefault(); void ask(input); }}>
            <input value={input} onChange={(e) => setInput(e.target.value)} placeholder={status?.available ? "Ask anything about ORBIS, satellites or debris…" : "unavailable"}
              disabled={!status?.available || busy} maxLength={2000} />
            <button disabled={!status?.available || busy || !input.trim() || msgs.some((m) => m.typing)}>Send</button>
          </form>
          <p className="lluvia-foot">Numbers come from ORBIS's tools (shown under each answer). No collision probability without covariance.
            LLUVIA cannot authorise or execute manoeuvres.</p>
        </aside>
      )}
    </>
  );
}
