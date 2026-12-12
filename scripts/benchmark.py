"""ORBIS Phase 08 backend benchmark — every number printed is measured on THIS machine, now.

    python scripts/benchmark.py                       # in-process engine timings only
    python scripts/benchmark.py --host 127.0.0.1:3000 # + live server: WebSocket sync, disconnect detection, server memory/CPU

Writes data/benchmarks/backend-<hostname>-<time>.json. Run it on the host laptop (broadcast latency uses the
server's clock, so it is only meaningful on the same machine; from another laptop use the command round trip).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import platform
import socket
import statistics as st
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT)]


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(p / 100 * (len(xs) - 1))))]


def summary(ms: list[float]) -> dict:
    return {"n": len(ms), "mean_ms": round(st.mean(ms), 3), "p50_ms": round(pct(ms, 50), 3), "p95_ms": round(pct(ms, 95), 3),
            "max_ms": round(max(ms), 3)}


def timed(fn, n):
    out = []
    for _ in range(n):
        t = time.perf_counter()
        fn()
        out.append((time.perf_counter() - t) * 1000)
    return out


def engines() -> dict:
    from app.orbital_physics.numerical import propagate_numeric
    from app.orbital_physics.twobody import circular_state, propagate
    from app.sessions.manager import MissionSession
    from app.simulation.scenarios import SCENARIOS
    res = {}
    r0, v0 = circular_state(550, 53, 40, 0)
    res["propagation_two_body_analytic"] = summary(timed(lambda: propagate(r0, v0, 5700.0), 500))
    res["propagation_numerical_dop853_one_orbit"] = summary(timed(lambda: propagate_numeric(r0, v0, 5700.0), 20))
    res["propagation_numerical_dop853_j2_one_orbit"] = summary(timed(lambda: propagate_numeric(r0, v0, 5700.0, j2=True), 20))
    res["scenario_load"] = {sid: summary(timed(lambda sid=sid: MissionSession("b").load_scenario(sid), 10)) for sid in SCENARIOS}
    s = MissionSession("b")
    s.load_scenario("SYN-A")
    res["candidate_validation"] = summary(timed(lambda: s._simulate(120.0, (0.0, 0.6, 0.0)), 20))
    try:
        from intelligence import config as C
        if (C.MODELS_DIR / "registry.json").exists():
            from intelligence.inference import Engine
            t = time.perf_counter()
            eng = Engine()
            res["model_load_s"] = round(time.perf_counter() - t, 2)
            ev = eng.events[eng.events["split"] == "test"]
            ids = [int(i) for i in ev.index[:200]]
            ok = []
            for i in ids:
                try:
                    eng.predict(i, 2.0)
                    ok.append(i)
                except Exception:
                    pass
                if len(ok) >= 30:
                    break
            res["model_inference_h2"] = summary([timed(lambda i=i: eng.predict(i, 2.0), 1)[0] for i in ok])
        else:
            res["model_inference_h2"] = "pending — no trained models"
    except Exception as exc:
        res["model_inference_h2"] = f"failed: {type(exc).__name__}: {exc}"
    return res


async def live(host: str, samples: int) -> dict:
    import urllib.request
    import websockets
    url = f"ws://{host}/ws/mission/orbis-default?role="

    def get(path):
        with urllib.request.urlopen(f"http://{host}{path}", timeout=10) as r:
            return json.loads(r.read())

    get("/api/system/metrics")  # prime the CPU counter
    sim = await websockets.connect(url + "simulator", max_size=2**24)
    gs = await websockets.connect(url + "ground_station", max_size=2**24)
    arr: dict[str, dict[int, tuple[float, dict]]] = {"sim": {}, "gs": {}}
    lat: list[float] = []

    async def reader(name, ws, stop):
        while not stop.is_set():
            try:
                raw = await asyncio.wait_for(ws.recv(), 1)
            except asyncio.TimeoutError:
                continue
            now = time.time()
            m = json.loads(raw)
            if m.get("type") == "STATE_UPDATE":
                arr[name][m["seq"]] = (now, m["payload"])
                if name == "sim":
                    lat.append((now - m["server_time"]) * 1000)

    stop = asyncio.Event()
    tasks = [asyncio.create_task(reader("sim", sim, stop)), asyncio.create_task(reader("gs", gs, stop))]
    t0 = time.time()
    while len(arr["sim"]) < samples and time.time() - t0 < samples / 3 + 10:
        await asyncio.sleep(0.2)
    dur = time.time() - t0
    stop.set()
    await asyncio.gather(*tasks)
    common = sorted(set(arr["sim"]) & set(arr["gs"]))
    skew = [abs(arr["sim"][q][0] - arr["gs"][q][0]) * 1000 for q in common]
    mism = sum(arr["sim"][q][1] != arr["gs"][q][1] for q in common)

    # command round trip (ground station -> ACK) using a harmless SELECT_OBJECT
    rtt = []
    for _ in range(20):
        cid = uuid.uuid4().hex
        t = time.perf_counter()
        await gs.send(json.dumps({"type": "SELECT_OBJECT", "command_id": cid, "session_id": "orbis-default", "payload": {"object_id": "VYM-1"}}))
        while True:
            m = json.loads(await gs.recv())
            if m.get("type") in ("COMMAND_ACK", "COMMAND_REJECTED") and m["payload"].get("command_id") == cid:
                rtt.append((time.perf_counter() - t) * 1000)
                break

    # disconnect detection: abrupt drop of the simulator's TCP connection (no close handshake, like a pulled
    # network), timed until the ground station receives the presence change
    t = time.perf_counter()
    sim.transport.abort()
    detect = None
    while detect is None:
        m = json.loads(await asyncio.wait_for(gs.recv(), 10))
        if m.get("type") == "CLIENT_PRESENCE" and not m["payload"].get("simulator"):
            detect = (time.perf_counter() - t) * 1000
    await gs.close()
    return {
        "state_rate_msg_s": round(len(arr["sim"]) / dur, 2),
        "broadcast_latency_same_host": summary(lat) if lat else None,
        "cross_client_skew": summary(skew) if skew else None,
        "payload_mismatches": f"{mism}/{len(common)}",
        "command_round_trip": summary(rtt),
        "disconnect_detected_ms": round(detect, 1),
        "server_process": get("/api/system/metrics"),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", help="running ORBIS server, e.g. 127.0.0.1:3000 or 192.168.1.100:3000")
    ap.add_argument("--samples", type=int, default=100)
    a = ap.parse_args()
    out = {"kind": "backend", "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "machine": socket.gethostname(),
           "platform": platform.platform(), "python": platform.python_version(), "cpu": platform.processor(),
           "engines": engines()}
    if a.host:
        out["live_server"] = asyncio.run(live(a.host, a.samples))
    d = ROOT / "data" / "benchmarks"
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"backend-{socket.gethostname()}-{int(time.time())}.json"
    path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))
    print(f"\nsaved {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
