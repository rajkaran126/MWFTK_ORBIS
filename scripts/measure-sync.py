"""Measure real synchronization latency against a running VYOMA server.

    python scripts/measure-sync.py [--host 127.0.0.1:8000] [--samples 100]

Connects a simulator client and a ground-station client and reports:
  * broadcast latency  = client receive time - server send time   (valid only when this script runs
                         on the server host, so both use the same clock; on another machine use the
                         command round trip instead)
  * cross-client skew  = |arrival(simulator) - arrival(ground station)| for the SAME seq
  * command round trip = ground-station PAUSE/PLAY -> ACK, and -> CLOCK_UPDATE seen by the simulator
  * state rate         = STATE_UPDATE messages per second
Both clients must receive identical payloads for identical seq numbers; mismatches are counted.
"""
import argparse
import asyncio
import json
import statistics
import time
import uuid

import websockets

ap = argparse.ArgumentParser()
ap.add_argument("--host", default="127.0.0.1:8000")
ap.add_argument("--samples", type=int, default=100)
args = ap.parse_args()
URL = f"ws://{args.host}/ws/mission/vyoma-default?role="


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(p / 100 * len(xs)))]


async def main():
    async with websockets.connect(URL + "simulator") as sim, websockets.connect(URL + "ground_station") as gs:
        arrivals = {"sim": {}, "gs": {}}
        payloads = {"sim": {}, "gs": {}}
        latency = []
        clock_seen = asyncio.Event()

        async def reader(name, ws):
            async for raw in ws:
                t = time.time()
                m = json.loads(raw)
                if m["type"] == "STATE_UPDATE":
                    arrivals[name][m["seq"]] = t
                    payloads[name][m["seq"]] = m["payload"]
                    latency.append((t - m["server_time"]) * 1000)
                elif m["type"] == "CLOCK_UPDATE" and name == "sim":
                    clock_seen.set()
                elif m["type"] in ("COMMAND_ACK", "COMMAND_REJECTED") and name == "gs":
                    acks[m["payload"]["command_id"]] = (t, m["type"])

        acks: dict = {}
        tasks = [asyncio.create_task(reader("sim", sim)), asyncio.create_task(reader("gs", gs))]
        t0 = time.time()
        while min(len(arrivals["sim"]), len(arrivals["gs"])) < args.samples:
            await asyncio.sleep(0.05)
        rate = len(arrivals["sim"]) / (time.time() - t0)

        rtts, propagation = [], []
        for kind in ("PAUSE", "PLAY", "PAUSE"):
            cid = uuid.uuid4().hex
            clock_seen.clear()
            sent = time.time()
            await gs.send(json.dumps({"type": kind, "command_id": cid, "session_id": "vyoma-default"}))
            await asyncio.wait_for(clock_seen.wait(), 5)
            propagation.append((time.time() - sent) * 1000)
            while cid not in acks:
                await asyncio.sleep(0.005)
            rtts.append((acks[cid][0] - sent) * 1000)
        for t in tasks:
            t.cancel()

    common = set(arrivals["sim"]) & set(arrivals["gs"])
    skew = [abs(arrivals["sim"][s] - arrivals["gs"][s]) * 1000 for s in common]
    mismatches = sum(payloads["sim"][s] != payloads["gs"][s] for s in common)
    print(f"server            {args.host}")
    print(f"state rate        {rate:.1f} msg/s")
    print(f"broadcast latency median {statistics.median(latency):.2f} ms  p95 {pct(latency, 95):.2f} ms  (same-host clock)")
    print(f"cross-client skew median {statistics.median(skew):.2f} ms  p95 {pct(skew, 95):.2f} ms  over {len(common)} shared samples")
    print(f"payload mismatches {mismatches} / {len(common)}")
    print(f"command -> ACK     {', '.join(f'{x:.1f}' for x in rtts)} ms")
    print(f"command -> other client CLOCK_UPDATE {', '.join(f'{x:.1f}' for x in propagation)} ms")


asyncio.run(main())
