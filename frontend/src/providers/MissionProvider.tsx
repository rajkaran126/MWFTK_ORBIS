import { initialCatalogue } from "../simulation/groundPaths";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useLocation } from "react-router-dom";
import type { DecisionState,
  ClientRole, CommandResult, CommandType, MissionState, ServerEvent, SessionSnapshot,
} from "../types/mission";

const DEFAULT_SESSION = "orbis-default";
const HEARTBEAT_MS = 2000;
const STALE_MS = 2500; // no message for this long => state is stale
const COMMAND_TIMEOUT_MS = 5000;

type Send = (type: CommandType, payload?: Record<string, unknown>, opts?: { bindGeneration?: boolean }) => Promise<CommandResult>;
interface Ctx { state: MissionState; sendCommand: Send }
const MissionContext = createContext<Ctx | null>(null);

export function roleForPath(path: string): ClientRole {
  if (path.startsWith("/simulator")) return "simulator";
  if (path.startsWith("/ground-station")) return "ground_station";
  return "home";
}

/** Mission Link device token for this browser and role (issued by pairing; kept in localStorage). */
export const deviceKey = (role: ClientRole) => `orbis.device.${role}`;

function wsUrl(role: ClientRole) {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  return `${proto}://${location.host}/ws/mission/${DEFAULT_SESSION}?role=${role}`;
}
/** Device token sent as a WebSocket subprotocol (kept out of URLs and server access logs). */
function wsProtocols(role: ClientRole): string[] {
  const dev = typeof localStorage !== "undefined" ? localStorage.getItem(deviceKey(role)) : null;
  return dev && /^[0-9a-f-]{36}$/i.test(dev) ? ["orbis", `device.${dev}`] : ["orbis"];
}
const LINK_TIMEOUT_MS = 6000; // Mission Link: no server traffic for 6 s => connection lost, reconnect

// crypto.randomUUID only exists in secure contexts; LAN http:// pages need a fallback.
const newId = () =>
  typeof crypto !== "undefined" && "randomUUID" in crypto
    ? crypto.randomUUID()
    : `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;

const INITIAL: MissionState = {
  connection: "connecting", stale: true, session: null, presence: {}, latencyMs: null, lastMessageAt: null,
  clock: null, objects: [], stateReceivedAt: null, serverTime: null, orientation: null, seq: 0, lastCommand: null,
};

/**
 * Root-level mission connection. Survives navigation; the socket re-opens only when the client's
 * role changes. All state is the server's: a snapshot on (re)connect replaces local state, stale or
 * out-of-order messages are discarded, and nothing is simulated locally.
 */
export function MissionProvider({ children }: { children: ReactNode }) {
  const role = roleForPath(useLocation().pathname);
  const [state, setState] = useState<MissionState>(INITIAL);
  const wsRef = useRef<WebSocket | null>(null);
  const pending = useRef(new Map<string, { resolve: (r: CommandResult) => void; timer: ReturnType<typeof setTimeout>; type: CommandType }>());
  const genRef = useRef<number | null>(null);
  const attempt = useRef(0);

  useEffect(() => {
    let hb: ReturnType<typeof setInterval> | undefined;
    let retry: ReturnType<typeof setTimeout> | undefined;
    let disposed = false;
    // Only this new simulator view starts empty. Do not reset another client's mission.
    let selectedHere = role !== "simulator";
    let inspectedHere = selectedHere;
    const visibleCatalogue = (live: SessionSnapshot["live"]) => {
      if (!live || role !== "simulator") return live;
      const visible = selectedHere ? live : initialCatalogue(live);
      return {...visible,inspect:inspectedHere ? live.inspect : null,whatif:inspectedHere ? live.whatif : null};
    };
    let lastSeq = 0;
    let acked = -1; // last session revision acknowledged to the server (Mission Link)
    let lastRttMs: number | null = null;
    let lastClockOffsetMs: number | null = null;

    const applySnapshot = (snap: SessionSnapshot, msg: ServerEvent) => {
      snap = {...snap,live:visibleCatalogue(snap.live)};
      genRef.current = snap.generation;
      lastSeq = msg.seq ?? lastSeq;
      setState((s) => ({
        ...s, session: snap, presence: snap.presence, clock: snap.clock, objects: snap.objects,
        stateReceivedAt: performance.now(), serverTime: msg.server_time ?? null, seq: lastSeq,
        orientation: snap.gmst_rad !== undefined && snap.sun_eci ? { gmst_rad: snap.gmst_rad, sun_eci: snap.sun_eci, moon_eci_km: snap.moon_eci_km, planets_eci_au: snap.planets_eci_au } : s.orientation,
        lastMessageAt: Date.now(), stale: false, presentationAt: performance.now(),
      }));
    };

    const connect = () => {
      const ws = new WebSocket(wsUrl(role), wsProtocols(role));
      wsRef.current = ws;
      lastSeq = 0; // a new connection starts a fresh sequence window via its snapshot
      acked = -1;
      ws.onopen = () => {
        attempt.current = 0;
        setState((s) => ({ ...s, connection: "open" }));
        hb = setInterval(beat, HEARTBEAT_MS);
      };
      let lastBeat = performance.now();
      const beat = () => {
        if (ws.readyState !== 1) return;
        lastBeat = performance.now();
        ws.send(JSON.stringify({
          type: "HEARTBEAT",
          client_ts: lastBeat,
          client_epoch_ms: Date.now(),
          rtt_ms: lastRttMs,
          clock_offset_ms: lastClockOffsetMs,
          applied_revision: acked >= 0 ? acked : undefined,
          generation: genRef.current ?? undefined,
        }));
      };
      ws.onmessage = (e) => {
        // Chrome delays timers in hidden tabs (a second tab in the same window), which starved the interval heartbeat
        // and dropped the link every ~20 s; incoming messages are still handled promptly, so answer them when overdue.
        if (performance.now() - lastBeat > HEARTBEAT_MS) beat();
        const msg = JSON.parse(e.data) as ServerEvent;
        if (msg.type === "LINK_REFUSED") {
          setState((s) => ({ ...s, linkRefused: msg.payload as { reason: string; code: number } }));
          return;
        }
        // acknowledge each new session revision once it has been received (applied below, synchronously)
        if (typeof msg.revision === "number" && msg.revision > acked && ws.readyState === 1) {
          acked = msg.revision;
          const gen = msg.generation ?? genRef.current ?? undefined;
          queueMicrotask(() => ws.readyState === 1 && ws.send(JSON.stringify({ type: "ACK", revision: acked, generation: gen })));
        }
        if (msg.type === "SESSION_SNAPSHOT" || msg.type === "SCENARIO_CHANGED" || msg.type === "SIMULATION_RESET" || msg.type === "MANOEUVRE_EXECUTED") {
          if (msg.type === "SESSION_SNAPSHOT") setState((s) => ({ ...s, live: null, linkRefused: null, link: (msg.payload as { link?: MissionState["link"] }).link ?? s.link }));
          if (msg.type !== "SESSION_SNAPSHOT" && (msg.seq ?? 0) <= lastSeq) return;
          return applySnapshot(msg.payload as SessionSnapshot, msg);
        }
        if (msg.seq !== undefined) {
          if (msg.seq <= lastSeq) return; // duplicate or out of order: discard
          lastSeq = msg.seq;
        }
        if (msg.generation !== undefined && genRef.current !== null && msg.generation !== genRef.current &&
            (msg.type === "STATE_UPDATE" || msg.type === "CLOCK_UPDATE")) {
          ws.send(JSON.stringify({ type: "REQUEST_SNAPSHOT" })); // we missed a timeline change: resync
          return;
        }
        if (msg.type === "LIVE_SELECTED") selectedHere = true;
        if (msg.type === "LIVE_INSPECT") inspectedHere = true;
        if (msg.type === "MODE_CHANGED" && role === "simulator") selectedHere = inspectedHere = false;
        const incomingLive = msg.type === "MODE_CHANGED" ? visibleCatalogue(msg.payload.live)
          : msg.type === "LIVE_CATALOGUE" ? visibleCatalogue(msg.payload) : undefined;
        if (msg.type === "COMMAND_ACK" || msg.type === "COMMAND_REJECTED") {
          const p = msg.payload as { command_id: string; reason?: string; duplicate?: boolean };
          const entry = pending.current.get(p.command_id);
          if (entry) {
            clearTimeout(entry.timer);
            pending.current.delete(p.command_id);
            const result = { ok: msg.type === "COMMAND_ACK", type: entry.type, reason: p.reason, duplicate: p.duplicate };
            entry.resolve(result);
            setState((s) => ({ ...s, lastCommand: result }));
          }
        }
        setState((s) => {
          const next: MissionState = { ...s, lastMessageAt: Date.now(), stale: false, seq: lastSeq };
          switch (msg.type) {
            case "CLIENT_PRESENCE":
              return { ...next, presence: msg.payload };
            case "LINK_STATUS":
              return { ...next, link: msg.payload };
            case "EVENT_LOGGED":
              return s.session ? { ...next, session: { ...s.session, events: [...s.session.events, ...msg.payload.events].slice(-500) } } : next;
            case "PREDICTION_READY":
              return s.session ? { ...next, session: { ...s.session, predictions: [...(s.session.predictions ?? []), msg.payload].slice(-20) } } : next;
            case "DECISION_UPDATED": case "CANDIDATE_VALIDATED": case "MANOEUVRE_AUTHORISED": case "MANOEUVRE_REJECTED":
            case "OPTIMIZATION_READY": case "COUNTERFACTUALS_READY": case "SCREENING_READY":
              return s.session ? { ...next, session: { ...s.session, ...(msg.payload as DecisionState), revision: msg.revision ?? s.session.revision } } : next;
            case "MODE_CHANGED":
              return s.session ? { ...next, clock: msg.payload.clock ?? s.clock, live: msg.payload.operating_mode === "simulation" ? null : s.live,
                session: { ...s.session, operating_mode: msg.payload.operating_mode, live: incomingLive } } : next;
            case "LIVE_CATALOGUE":
              return s.session ? { ...next, session: { ...s.session, live: incomingLive } } : next;
            case "LIVE_SELECTED":
              return s.session ? { ...next, session: { ...s.session, live: { ...(s.session.live ?? { available: true }), ...msg.payload } } } : next;
            case "LIVE_STATE":
              return { ...next, live: { payload: msg.payload, receivedAt: performance.now(), prev: s.live?.payload.catalogue_version === msg.payload.catalogue_version ? s.live?.payload : undefined } };
            case "LIVE_INSPECT": case "LIVE_WHATIF":
              return s.session ? { ...next, session: { ...s.session, live: { ...(s.session.live ?? { available: true }), ...msg.payload } } } : next;
            case "LIVE_SCREENING":
              return s.session ? { ...next, session: { ...s.session, live: { ...(s.session.live ?? { available: true }), screening: msg.payload.screening } } } : next;
            case "BRANCH_SELECTED":
              return s.session ? { ...next, session: { ...s.session, selected_branch: msg.payload.selected_branch } } : next;
            case "UI_NAVIGATE":
              return { ...next, navigate: { page: msg.payload.page, at: Date.now() } };
            case "PRESENTATION_STAGE_CHANGED":
              return s.session ? { ...next, presentationAt: performance.now(), session: { ...s.session, presentation: msg.payload.presentation } } : next;
            case "CAMERA_REQUESTED":
              return s.session ? { ...next, session: { ...s.session, camera_request: msg.payload } } : next;
            case "HEARTBEAT": {
              if (typeof msg.payload.client_ts !== "number") return next;
              const rtt = Math.max(0, performance.now() - msg.payload.client_ts);
              lastRttMs = Math.round(rtt * 100) / 100;
              if (typeof msg.payload.server_ts_ms === "number" && typeof msg.payload.client_epoch_ms === "number") {
                // NTP-inspired midpoint estimate (affected by network asymmetry)
                const midpoint = msg.payload.client_epoch_ms + rtt / 2;
                lastClockOffsetMs = Math.round((msg.payload.server_ts_ms - midpoint) * 100) / 100;
              }
              return { ...next, latencyMs: rtt / 2, clockOffsetMs: lastClockOffsetMs };
            }
            case "STATE_UPDATE":
              return {
                ...next, clock: msg.payload.clock ?? s.clock, objects: msg.payload.objects ?? s.objects, secondary: msg.payload.secondary_objects ?? s.secondary,
                stateReceivedAt: performance.now(), serverTime: msg.server_time ?? s.serverTime,
                orientation: msg.payload.gmst_rad !== undefined ? { gmst_rad: msg.payload.gmst_rad, sun_eci: msg.payload.sun_eci, moon_eci_km: msg.payload.moon_eci_km, planets_eci_au: msg.payload.planets_eci_au } : s.orientation,
                session: s.session && msg.payload.selected_object !== undefined
                  ? { ...s.session, selected_object: msg.payload.selected_object, revision: msg.revision ?? s.session.revision,
                      selected_conjunction: msg.payload.selected_conjunction ?? s.session.selected_conjunction }
                  : s.session,
              };
            case "CLOCK_UPDATE":
              return {
                ...next, clock: msg.payload.clock,
                session: s.session && msg.payload.event ? { ...s.session, events: [...s.session.events, msg.payload.event].slice(-50) } : s.session,
              };
            default:
              return next;
          }
        });
      };
      ws.onclose = (ev) => {
        clearInterval(hb);
        failPending("connection lost");
        if (disposed) return;
        if (ev.code === 4000) {
          // a newer connection of this role from this browser (another tab or window) took over: stop here instead of
          // reconnecting, or the two tabs would keep replacing each other
          setState((s) => ({ ...s, connection: "closed", stale: true, linkRefused: { reason: "This role is now open in another tab or window on this computer", code: 4000 } }));
          return;
        }
        // not paired / refused: retry slowly (pairing reloads the page); otherwise exponential backoff
        const refused = ev.code === 4401 || ev.code === 4403 || ev.code === 4409;
        const delay = refused ? 5000 : Math.min(10000, 500 * 2 ** attempt.current++);
        setState((s) => ({ ...s, connection: "reconnecting", stale: true }));
        retry = setTimeout(connect, delay);
      };
    };
    // first connect on the next tick: React's development double-mount then never opens a throw-away connection
    retry = setTimeout(connect, 0);

    // Stale-state watchdog: genuine indicator, also disables consequential controls.
    const watchdog = setInterval(() => {
      setState((s) => {
        // Mission Link: an open socket with no server traffic for 6 s is dead; close it so we reconnect + resync
        if (s.connection === "open" && s.lastMessageAt && Date.now() - s.lastMessageAt > LINK_TIMEOUT_MS) wsRef.current?.close();
        const stale = s.connection !== "open" || !s.lastMessageAt || Date.now() - s.lastMessageAt > STALE_MS;
        return stale === s.stale ? s : { ...s, stale };
      });
    }, 500);

    return () => {
      disposed = true;
      clearInterval(hb);
      clearInterval(watchdog);
      clearTimeout(retry);
      wsRef.current?.close();
      failPending("navigated away");
    };
  }, [role]);

  function failPending(reason: string) {
    pending.current.forEach((p) => {
      clearTimeout(p.timer);
      p.resolve({ ok: false, type: p.type, reason });
    });
    pending.current.clear();
  }

  const sendCommand: Send = useCallback((type, payload = {}, opts = {}) => {
    const ws = wsRef.current;
    if (!ws || ws.readyState !== WebSocket.OPEN) {
      const r: CommandResult = { ok: false, type, reason: "not connected to the mission server" };
      setState((s) => ({ ...s, lastCommand: r }));
      return Promise.resolve(r);
    }
    const command_id = newId();
    const msg = JSON.stringify({
      type, command_id, session_id: DEFAULT_SESSION, payload, issued_at: Date.now(),
      generation: opts.bindGeneration ? genRef.current ?? undefined : undefined,
    });
    return new Promise<CommandResult>((resolve) => {
      // Safe retry: on a missing acknowledgement the SAME command_id is sent once more. The server is
      // idempotent per command_id, so a retry can never apply a command (e.g. an approval) twice.
      const expire = (retried: boolean) => setTimeout(() => {
        const live = wsRef.current;
        const entry = pending.current.get(command_id);
        if (!retried && entry && live && live.readyState === WebSocket.OPEN) {
          live.send(msg);
          entry.timer = expire(true);
          return;
        }
        pending.current.delete(command_id);
        const r: CommandResult = { ok: false, type, reason: "no acknowledgement (timeout after one retry)" };
        setState((s) => ({ ...s, lastCommand: r }));
        resolve(r);
      }, COMMAND_TIMEOUT_MS);
      pending.current.set(command_id, { resolve, timer: expire(false), type });
      ws.send(msg);
    });
  }, []);

  const value = useMemo(() => ({ state, sendCommand }), [state, sendCommand]);
  return <MissionContext.Provider value={value}>{children}</MissionContext.Provider>;
}

function useCtx(): Ctx {
  const ctx = useContext(MissionContext);
  if (!ctx) throw new Error("useMission must be used inside MissionProvider");
  return ctx;
}

export const useMission = (): MissionState => useCtx().state;
export const useMissionCommand = (): Send => useCtx().sendCommand;
