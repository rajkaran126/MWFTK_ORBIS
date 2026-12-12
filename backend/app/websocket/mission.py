"""Mission WebSocket channel: /ws/mission/{session_id}?role=simulator|ground_station|home|observer

Every server message has the envelope
    {type, session_id, generation, revision, seq, server_time, payload}
seq increases monotonically per session; clients ignore anything with seq <= the last seen.
"""
import asyncio
import json
import time

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from app.core.logging import get_logger
from app.schemas.mission import Command

router = APIRouter()
log = get_logger("ws")

VALID_ROLES = {"simulator", "ground_station", "home", "observer"}
SEND_TIMEOUT_S = 1.0


async def flush_events(hub: "Hub", session) -> None:
    events = session.drain_events()
    if events:
        await hub.broadcast(session, "EVENT_LOGGED", {"events": events})


class Hub:
    """Connections per session + ordered broadcast."""

    def __init__(self) -> None:
        self.connections: dict[str, dict[str, WebSocket]] = {}

    def envelope(self, session, kind: str, payload: dict) -> str:
        session.seq += 1
        return json.dumps({
            "type": kind, "session_id": session.session_id, "generation": session.generation,
            "revision": session.revision, "seq": session.seq, "server_time": time.time(), "payload": payload,
        }, separators=(",", ":"))

    async def _send(self, ws: WebSocket, msg: str) -> None:
        try:
            await asyncio.wait_for(ws.send_text(msg), SEND_TIMEOUT_S)
        except Exception:
            pass  # the receive loop notices the disconnect and cleans up

    async def send(self, ws: WebSocket, session, kind: str, payload: dict) -> None:
        await self._send(ws, self.envelope(session, kind, payload))

    async def broadcast(self, session, kind: str, payload: dict) -> None:
        conns = list(self.connections.get(session.session_id, {}).values())
        if not conns:
            return
        msg = self.envelope(session, kind, payload)
        await asyncio.gather(*(self._send(ws, msg) for ws in conns))


async def simulation_loop(app, hz: float) -> None:
    """The single authoritative tick: advance the shared clock, then broadcast state."""
    period = 1.0 / hz
    last = time.monotonic()
    from app.core.config import get_settings
    live_period = 1.0 / max(0.2, get_settings().orbis_live_state_hz)
    next_live = 0.0
    while True:
        await asyncio.sleep(period)
        now = time.monotonic()
        dt, last = now - last, now
        hub: Hub = app.state.hub
        for session in app.state.sessions.all():
            try:
                fired = session.advance(dt)
            except Exception:
                log.exception("tick failed", extra={"ctx": {"session": session.session_id}})
                continue
            for event in fired:
                if event.get("kind") == "MANOEUVRE_EXECUTED":  # authoritative state changed: full resync on every laptop
                    await hub.broadcast(session, "MANOEUVRE_EXECUTED", session.snapshot())
                if event.get("kind") == "SIMULATION_END":
                    await hub.broadcast(session, "CLOCK_UPDATE", {"clock": session.clock.to_dict(), "event": event})
            from app.presentation import director
            try:
                for kind, payload in director.tick(session, dt):
                    await hub.broadcast(session, kind, payload)
            except Exception:
                log.exception("presentation tick failed", extra={"ctx": {"session": session.session_id}})
            await hub.broadcast(session, "STATE_UPDATE", session.state_payload())
            await flush_events(hub, session)
        # Live monitoring: ONE SGP4 evaluation on the UTC clock, the same samples to every live client.
        monitor = getattr(app.state, "live", None)
        if monitor is not None and now >= next_live:
            next_live = now + live_period
            live_sessions = [s for s in app.state.sessions.all() if s.operating_mode == "live_monitoring"]
            if live_sessions and monitor.version:
                try:
                    monitor.compute()
                    for s in live_sessions:
                        payload = monitor.state_payload(s.live_selected)
                        if payload:
                            await hub.broadcast(s, "LIVE_STATE", payload)
                except Exception:
                    log.exception("live state failed")
            if live_sessions:
                monitor.iss.start()
            elif monitor.iss._task is not None:
                await monitor.iss.stop()


async def _run_prediction(ws, hub, session, cmd, role) -> None:
    """Operator command: genuine inference on a historical CDM event (runs in a worker thread)."""
    from app.api.intelligence import publish
    from intelligence.inference import InsufficientData
    base = {"command_id": cmd.command_id, "type": cmd.type}
    if role != "ground_station":
        await hub.send(ws, session, "COMMAND_REJECTED", {**base, "reason": "RUN_PREDICTION requires the ground-station operator role"})
        return
    try:
        event_id, horizon = int(cmd.payload["event_id"]), float(cmd.payload.get("horizon_days", 2.0))
    except (KeyError, TypeError, ValueError):
        await hub.send(ws, session, "COMMAND_REJECTED", {**base, "reason": "payload needs integer event_id and optional horizon_days"})
        return
    await hub.send(ws, session, "COMMAND_ACK", {**base, "status": "running"})
    try:
        res = await ws.app.state.predictions.predict(event_id, horizon)
    except (RuntimeError, KeyError, InsufficientData) as exc:
        reason = f"unknown event {event_id}" if isinstance(exc, KeyError) else str(exc)
        session.log("PREDICTION_FAILED", f"Event {event_id} @ {horizon:g} d: {reason}", command_id=cmd.command_id)
        await hub.send(ws, session, "ERROR", {**base, "reason": reason})
        await flush_events(hub, session)
        return
    await publish(ws.app, res)


async def _live_pair(ws, hub, session, cmd, role) -> None:
    """Multi-satellite conjunction inspection (either laptop) and hypothetical what-if (operator), off the event loop."""
    from app.live.proximity import inspect
    from app.live.whatif import whatif
    base = {"command_id": cmd.command_id, "type": cmd.type}
    m = ws.app.state.live
    if session.operating_mode != "live_monitoring" or not m.entries:
        await hub.send(ws, session, "COMMAND_REJECTED", {**base, "reason": "live monitoring mode with a loaded catalogue is required"})
        return
    try:
        if cmd.type == "LIVE_INSPECT":
            if role not in ("ground_station", "simulator"):
                raise ValueError("LIVE_INSPECT requires a simulator or ground-station client")
            ids = [int(x) for x in (cmd.payload.get("norad_ids") or [])][:4]
            if len(ids) == 1 or any(m.entry(i) is None for i in ids):
                raise ValueError("choose 2-4 catalogued objects (or an empty list to clear)")
        else:
            if role != "ground_station":
                raise ValueError("LIVE_WHATIF requires the ground-station operator role")
            pair = (session.live_inspect or {}).get("pairs") or []
            if not pair:
                raise ValueError("inspect a pair of satellites first")
            lead = float(cmd.payload.get("lead_s", 600.0))
            if not 60 <= lead <= 6 * 3600:
                raise ValueError("lead_s must be 60 s - 6 h")
    except (TypeError, ValueError) as exc:
        await hub.send(ws, session, "COMMAND_REJECTED", {**base, "reason": str(exc)})
        return
    await hub.send(ws, session, "COMMAND_ACK", {**base, "status": "computing"})
    try:
        if cmd.type == "LIVE_INSPECT":
            session.live_inspect = await asyncio.to_thread(inspect, m, ids) if ids else None
            session.live_whatif = None
            payload, kind = {"inspect": session.live_inspect, "whatif": None}, "LIVE_INSPECT"
            session.log("LIVE_INSPECT", f"Conjunction inspection of {ids}: " + ("; ".join(
                f"{p['name_a']} / {p['name_b']} {p['miss_km']:.1f} km" for p in session.live_inspect["pairs"][:3]) if ids else "cleared"),
                command_id=cmd.command_id)
        else:
            p0 = session.live_inspect["pairs"][0]
            tgt = cmd.payload.get("target_km")
            session.live_whatif = await asyncio.to_thread(whatif, m, p0["a"], p0["b"], lead, float(tgt) if tgt else None)
            payload, kind = {"whatif": session.live_whatif}, "LIVE_WHATIF"
            w = session.live_whatif
            session.log("LIVE_WHATIF", f"Hypothetical what-if {w['id']} ({w['name_primary']} vs {w['name_secondary']}): |dv| {w['dv_m_s']:.3f} m/s, "
                        f"twin miss {w['original']['miss_km']:.2f} -> {(w['revised'] or {}).get('miss_km', float('nan')):.2f} km; "
                        f"{'representative' if w['representative'] else 'NOT representative of SGP4'}", command_id=cmd.command_id)
    except (ValueError, ArithmeticError) as exc:
        await hub.send(ws, session, "ERROR", {**base, "reason": str(exc)})
        return
    session.revision += 1
    await hub.broadcast(session, kind, payload)
    await flush_events(hub, session)


async def _live_screen(ws, hub, session, cmd, role) -> None:
    """Preliminary 24 h close-approach screening of the live selection against the public catalogue (read-only)."""
    from app.live.proximity import upcoming
    base = {"command_id": cmd.command_id, "type": cmd.type}
    m = ws.app.state.live
    if role not in ("ground_station", "simulator") or session.operating_mode != "live_monitoring" or session.live_selected is None:
        await hub.send(ws, session, "COMMAND_REJECTED", {**base, "reason": "LIVE_SCREEN needs live monitoring mode and a selected spacecraft"})
        return
    nid = session.live_selected
    await hub.send(ws, session, "COMMAND_ACK", {**base, "status": "screening"})
    res = await asyncio.to_thread(upcoming, m, nid, float(cmd.payload.get("hours", 24.0)))
    if session.live_selected != nid:
        return
    session.live_screening = res
    session.revision += 1
    session.log("LIVE_SCREENING", f"Preliminary screening of NORAD {nid}: {len(res['events'])} approaches < {res['report_threshold_km']:g} km "
                f"in {res['window_hours']:g} h ({len(res.get('co_located', []))} co-located objects excluded)", command_id=cmd.command_id)
    await hub.broadcast(session, "LIVE_SCREENING", {"screening": res})
    await flush_events(hub, session)


async def _screen(ws, hub, session, cmd, role) -> None:
    """09G: KD-tree secondary screening on the synthetic population (off the event loop; read-only inputs)."""
    from app.digital_twin.screening import population, screen
    from app.sessions.manager import CommandError
    base = {"command_id": cmd.command_id, "type": cmd.type}
    if role != "ground_station" or session.operating_mode != "simulation" or session.scenario is None:
        await hub.send(ws, session, "COMMAND_REJECTED", {**base, "reason": "RUN_SCREENING: ground-station operator, Simulation mode only"})
        return
    try:
        paths = session.screening_inputs(cmd.payload.get("candidate_id"))
    except CommandError as exc:
        await hub.send(ws, session, "COMMAND_REJECTED", {**base, "reason": str(exc)})
        return
    gen, t0, t1 = session.generation, session.clock.sim_time, session.scenario.duration_s
    objs = population(session.scenario.scenario_id, paths["original"])
    await hub.send(ws, session, "COMMAND_ACK", {**base, "status": "screening"})
    results = await asyncio.to_thread(lambda: {k: screen(f, objs, t0, t1) for k, f in paths.items()})
    if session.generation != gen:
        return
    session.apply_screening(results, objs, cmd.command_id)
    await hub.broadcast(session, "SCREENING_READY", session.decision_state())
    await flush_events(hub, session)


async def _optimize(ws, hub, session, cmd, role) -> None:
    """09E/F: run the optimisers off the event loop (they only READ the session), then validate proposals on the loop."""
    from app.digital_twin.optimize import Problem, optimise
    base = {"command_id": cmd.command_id, "type": cmd.type}
    reason = None
    sandbox = session.scenario is not None and session.scenario.provenance == "sandbox_scenario"
    if role != "ground_station" and not (sandbox and role == "simulator"):  # the Simulator may optimise only in the sandbox
        reason = "OPTIMIZE_MANOEUVRE requires the ground-station operator role"
    elif session.operating_mode != "simulation" or session.scenario is None or session.conjunction is None:
        reason = "optimisation runs on synthetic scenarios only (switch to Simulation mode)"
    elif session.presentation.get("active"):
        reason = "a presentation is running"
    if reason:
        await hub.send(ws, session, "COMMAND_REJECTED", {**base, "reason": reason})
        return
    w = cmd.payload.get("weights") or [1.0, 1.0, 1.0]
    try:
        weights = tuple(float(x) for x in w)
        assert len(weights) == 3 and all(0 <= x <= 10 for x in weights) and sum(weights) > 0
    except (TypeError, ValueError, AssertionError):
        await hub.send(ws, session, "COMMAND_REJECTED", {**base, "reason": "weights must be three numbers in [0, 10]"})
        return
    from app.digital_twin.twin import fingerprint
    gen = session.generation
    prim, sec = session._primary_secondary()
    fp = fingerprint(prim)
    pb = Problem(prim, sec, session.clock.sim_time, session.scenario.duration_s, session.conjunction["tca_s"], session.dv_used_m_s)
    await hub.send(ws, session, "COMMAND_ACK", {**base, "status": "optimising"})
    t0 = time.perf_counter()
    report = await asyncio.to_thread(optimise, pb, weights)
    report["seconds_total"] = time.perf_counter() - t0
    if session.generation != gen or fingerprint(session._primary_secondary()[0]) != fp:
        session.log("OPTIMIZATION_DISCARDED", "Optimisation result discarded: timeline changed while it ran", command_id=cmd.command_id)
        await flush_events(hub, session)
        return
    session.apply_optimization(report, cmd.command_id)
    await hub.broadcast(session, "OPTIMIZATION_READY", session.decision_state())
    await flush_events(hub, session)


async def _live_refresh(ws, hub, session, cmd, role) -> None:
    """Operator-requested catalogue refresh. The provider still enforces CelesTrak's minimum re-fetch interval."""
    base = {"command_id": cmd.command_id, "type": cmd.type}
    if role != "ground_station":
        await hub.send(ws, session, "COMMAND_REJECTED", {**base, "reason": "LIVE_REFRESH requires the ground-station operator role"})
        return
    monitor = ws.app.state.live
    if monitor.loading:
        await hub.send(ws, session, "COMMAND_REJECTED", {**base, "reason": "catalogue refresh already in progress"})
        return
    await hub.send(ws, session, "COMMAND_ACK", {**base, "status": "refreshing"})
    meta = await monitor.refresh(force=True)
    for s in ws.app.state.sessions.all():
        s.log("LIVE_CATALOGUE", f"Live catalogue {meta['catalogue_version']}: {meta['objects']} objects "
              + ", ".join(f"{f['group']} {f['source']}" for f in meta["feeds"]), command_id=cmd.command_id)
        if s.live_selected is not None:
            s.live_track = monitor.track(s.live_selected)
        await hub.broadcast(s, *s.live_catalogue_event())
        await flush_events(hub, s)


async def _start_presentation(ws, hub, session, cmd, role) -> None:
    """Start (or restart) the presentation after genuine preloading; every readiness item is measured."""
    import hmac
    from app.core.config import get_settings
    from app.database.connection import check_database
    from app.presentation import director
    from app.prediction.service import summary
    from app.sessions.manager import MissionSession
    from app.simulation.scenarios import SCENARIOS
    base = {"command_id": cmd.command_id, "type": cmd.type}
    if cmd.command_id in session._processed:
        await hub.send(ws, session, "COMMAND_ACK", {**base, "duplicate": True})
        return
    reason = None
    if "SYN-A" not in SCENARIOS:
        reason = "the guided presentation is switched off: it used the made-up demo scenarios, which were removed"
    elif role != "ground_station":
        reason = "START_PRESENTATION requires the ground-station operator role"
    elif not hmac.compare_digest(str(cmd.payload.get("operator_token", "")), get_settings().orbis_operator_token):
        reason = "operator authorisation failed (invalid operator token)"
    if reason:
        session.log("COMMAND_REJECTED", f"START_PRESENTATION rejected: {reason}", command_id=cmd.command_id, role=role)
        await hub.send(ws, session, "COMMAND_REJECTED", {**base, "reason": reason})
        await flush_events(hub, session)
        return
    session._processed[cmd.command_id] = (True, {**base})
    await hub.send(ws, session, "COMMAND_ACK", {**base, "status": "preparing"})
    checks, pred, note = [], None, None

    def add(check, status, detail, t0):
        checks.append({"check": check, "status": status, "detail": detail, "ms": round((time.perf_counter() - t0) * 1000, 1)})

    t0 = time.perf_counter()
    svc = ws.app.state.predictions
    if svc.status == "ok":
        try:
            eid, why = await svc.demo_event(director.DEMO_HORIZON_DAYS)
            add("demo_event", "ok" if eid is not None else "warn", f"CDM event {eid}: {why}", t0)
            t0 = time.perf_counter()
            if eid is not None:
                res = await svc.predict(eid, director.DEMO_HORIZON_DAYS)  # genuine inference = warm-up
                pred = {**summary(res), "selection": why}
                add("inference_warmup", "ok", f"{res['model_version']} on event {eid} (48-h gate)", t0)
        except Exception as exc:  # never hide: fall back, labelled
            add("inference_warmup", "fail", f"{type(exc).__name__}: {exc}", t0)
    else:
        add("models", "warn", f"models {svc.status}: {svc.detail}", t0)
    if pred is None:
        note = "Fallback: no model output available — the decision uses the physical screening only."
    t0 = time.perf_counter()
    for sid in SCENARIOS:  # preload + verify every demonstration scenario on an independent session
        MissionSession(f"pre-{sid}").load_scenario(sid)
    add("scenarios", "ok", f"{len(SCENARIOS)} synthetic scenarios loaded; baseline trajectories and conjunctions computed", t0)
    t0 = time.perf_counter()
    dry = MissionSession("pre-twin")
    dry.load_scenario("SYN-A")
    c = dry._simulate(director.BURN_LEAD_S, director.CANDIDATE_B_TRIALS[0])
    add("candidate_dry_run", "ok" if c["status"] == "validated" else "warn",
        f"digital twin dry run: miss {c['original']['miss_km']:.3f} -> {c['revised']['miss_km']:.3f} km ({c['status']})", t0)
    t0 = time.perf_counter()
    db = await check_database()
    add("database", "ok" if db.get("status") == "ok" else "warn", f"{db.get('status')}: {db.get('detail') or 'optional for the demo'}", t0)
    pres = session.presence()
    checks.append({"check": "clients", "status": "ok" if pres.get("simulator") and pres.get("ground_station") else "warn",
                   "detail": f"simulator x{pres.get('simulator', 0)}, ground station x{pres.get('ground_station', 0)}"
                             " (textures and models preload in the simulator browser)", "ms": 0.0})
    for kind, payload in director.start(session, {"readiness": checks, "prediction": pred, "prediction_note": note}):
        await hub.broadcast(session, kind, payload)
    await flush_events(hub, session)


async def link_watchdog(app) -> None:
    """Mission Link: drop clients silent for > 6 s and refresh everyone's link status every 2 s."""
    from app.link.manager import HEARTBEAT_S
    hub: Hub = app.state.hub
    while True:
        await asyncio.sleep(HEARTBEAT_S)
        try:
            link = app.state.link
            link.degraded()
            for cid in link.timed_out():
                p = link.peers.get(cid)
                if p is not None and p.role in ("simulator", "ground_station"):
                    for s in app.state.sessions.all():
                        s.log("LINK_TIMEOUT", f"{p.role.replace('_', ' ')} silent for > 6 s: disconnected")
                for conns in hub.connections.values():
                    ws = conns.get(cid)
                    if ws is not None:
                        try:
                            await ws.close(code=4408)  # heartbeat timeout
                        except Exception:
                            pass
                link.leave(cid, reason="timeout")
            for s in app.state.sessions.all():
                await hub.broadcast(s, "LINK_STATUS", link.status(s.revision, generation=s.generation))
        except Exception:  # never let the watchdog die
            log.exception("link watchdog error")


@router.websocket("/ws/mission/{session_id}")
async def mission_ws(websocket: WebSocket, session_id: str, role: str = "observer", device: str | None = None):
    manager = websocket.app.state.sessions
    hub: Hub = websocket.app.state.hub
    session = manager.get(session_id)
    # The Mission Link device token travels in the WebSocket subprotocol header ("orbis", "device.<token>") so it
    # never appears in URLs or access logs. (?device= is still accepted for scripted clients.)
    protos = [p.strip() for p in websocket.headers.get("sec-websocket-protocol", "").split(",") if p.strip()]
    device = next((p[len("device."):] for p in protos if p.startswith("device.")), device)
    await websocket.accept(subprotocol="orbis" if "orbis" in protos else None)
    if session is None or role not in VALID_ROLES:
        await websocket.send_text(json.dumps({"type": "ERROR", "payload": {"reason": "unknown session or role"}}))
        await websocket.close(code=4404)
        return

    from app.link.manager import LinkError
    link = websocket.app.state.link
    client = manager.add_client(session, role)  # type: ignore[arg-type]
    try:
        replaced = link.admit(client.client_id, role, device)
    except LinkError as exc:
        manager.remove_client(session, client.client_id)
        await websocket.send_text(json.dumps({"type": "LINK_REFUSED", "payload": {"reason": exc.reason, "code": exc.code}}))
        await websocket.close(code=exc.code)
        return
    if replaced:  # same device reconnecting (snapshot recovery): the stale connection is closed
        old = hub.connections.get(session_id, {}).pop(replaced, None)
        manager.remove_client(session, replaced)
        link.peers.pop(replaced, None)  # the new connection already holds the role
        if old is not None:
            try:
                await old.close(code=4000)
            except Exception:
                pass
    hub.connections.setdefault(session_id, {})[client.client_id] = websocket
    if role in ("simulator", "ground_station"):
        session.log("CLIENT_CONNECTED", f"{role.replace('_', ' ')} connected", client_id=client.client_id)
    log.info("client joined", extra={"ctx": {"client": client.client_id, "role": role}})
    await hub.send(websocket, session, "SESSION_SNAPSHOT", {**session.snapshot(), "client_id": client.client_id, "role": role,
                                                            "link": link.status(session.revision, generation=session.generation)})
    await hub.broadcast(session, "CLIENT_PRESENCE", session.presence())
    await hub.broadcast(session, "LINK_STATUS", link.status(session.revision, generation=session.generation))

    try:
        while True:
            raw = await websocket.receive_text()
            link.heartbeat(client.client_id)  # any traffic counts as alive
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                await hub.send(websocket, session, "ERROR", {"reason": "invalid JSON"})
                continue
            if msg.get("type") == "HEARTBEAT":
                link.heartbeat(
                    client.client_id,
                    rtt_ms=msg.get("rtt_ms"),
                    clock_offset_ms=msg.get("clock_offset_ms"),
                    applied_revision=msg.get("applied_revision"),
                    generation=msg.get("generation"),
                )
                await hub.send(websocket, session, "HEARTBEAT", {
                    "client_ts": msg.get("client_ts"),
                    "client_epoch_ms": msg.get("client_epoch_ms"),
                    "server_ts_ms": round(time.time() * 1000.0, 2),
                })
                continue
            if msg.get("type") == "ACK":  # revision acknowledgement (Mission Link)
                link.heartbeat(client.client_id)
                before = link.status(session.revision, generation=session.generation)["state"]
                gen = msg.get("generation") if isinstance(msg.get("generation"), int) else session.generation
                if link.ack(client.client_id, int(msg.get("revision", -1)), generation=gen) and link.status(session.revision, generation=session.generation)["state"] != before:
                    await hub.broadcast(session, "LINK_STATUS", link.status(session.revision, generation=session.generation))
                continue
            if msg.get("type") == "REQUEST_SNAPSHOT":  # explicit resync after stale/gap detection
                await hub.send(websocket, session, "SESSION_SNAPSHOT", {**session.snapshot(), "client_id": client.client_id, "role": role})
                continue
            try:
                cmd = Command.model_validate(msg)
            except ValidationError as exc:
                await hub.send(websocket, session, "COMMAND_REJECTED", {
                    "command_id": msg.get("command_id"), "type": msg.get("type"),
                    "reason": "invalid command: " + "; ".join(e["msg"] for e in exc.errors()[:3])})
                continue
            if cmd.type in ("LIVE_INSPECT", "LIVE_WHATIF"):
                await _live_pair(websocket, hub, session, cmd, role)
                continue
            if cmd.type == "LIVE_SCREEN":
                await _live_screen(websocket, hub, session, cmd, role)
                continue
            if cmd.type == "RUN_SCREENING":
                await _screen(websocket, hub, session, cmd, role)
                continue
            if cmd.type == "OPTIMIZE_MANOEUVRE":
                await _optimize(websocket, hub, session, cmd, role)
                continue
            if cmd.type == "LIVE_REFRESH":
                await _live_refresh(websocket, hub, session, cmd, role)
                continue
            if cmd.type == "START_PRESENTATION":
                await _start_presentation(websocket, hub, session, cmd, role)
                continue
            if cmd.type == "RUN_PREDICTION":
                await _run_prediction(websocket, hub, session, cmd, role)
                continue
            accepted, ack, events = session.handle(cmd, role)  # type: ignore[arg-type]
            if not accepted and not ack.get("duplicate"):
                session.log("COMMAND_REJECTED", f"{cmd.type} rejected: {ack['reason']}", command_id=cmd.command_id, role=role)
            await hub.send(websocket, session, "COMMAND_ACK" if accepted else "COMMAND_REJECTED", ack)
            for kind, payload in events:
                await hub.broadcast(session, kind, payload)
            await flush_events(hub, session)
    except WebSocketDisconnect:
        pass
    finally:
        manager.remove_client(session, client.client_id)
        link.leave(client.client_id)
        hub.connections.get(session_id, {}).pop(client.client_id, None)
        if role in ("simulator", "ground_station"):
            session.log("CLIENT_DISCONNECTED", f"{role.replace('_', ' ')} disconnected", client_id=client.client_id)
        log.info("client left", extra={"ctx": {"client": client.client_id}})
        await hub.broadcast(session, "CLIENT_PRESENCE", session.presence())
        await hub.broadcast(session, "LINK_STATUS", link.status(session.revision, generation=session.generation))
