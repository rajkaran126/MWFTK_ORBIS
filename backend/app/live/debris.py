"""Catalogue-based debris detection over Space-Track public conjunctions (grouped by `spacetrack.group_events`).

For each conjunction that involves an object Space-Track types as DEBRIS it reports:
  * the threatened object (the other side: an active PAYLOAD, a ROCKET BODY, other debris or UNKNOWN);
  * the fragmentation source: Space-Track names fragments after their parent ("FENGYUN 1C DEB" -> "FENGYUN 1C");
  * the Pc trend across the published updates and a threat tier.
Threat tiers are VYOMA's DISPLAY rule on Space-Track's published Pc (configurable below), not an operational standard:
  HIGH      latest Pc >= HIGH_PC, or latest Pc >= ELEVATED_PC and Pc rose at least RISE_FACTOR x across updates
  ELEVATED  latest Pc >= ELEVATED_PC
  MONITOR   otherwise
No VYOMA model output is involved: every number is Space-Track's.
"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime, timezone

HIGH_PC, ELEVATED_PC, RISE_FACTOR = 1e-3, 1e-4, 10.0
TIERS = ("HIGH", "ELEVATED", "MONITOR")
_DEB = re.compile(r"^(.*?)\s+DEB\b")


def fragmentation_source(name: str | None) -> str | None:
    """Parent object named in a debris designation, e.g. 'COSMOS 2251 DEB' -> 'COSMOS 2251'; None if not stated."""
    m = _DEB.match((name or "").strip().upper())
    return m.group(1).strip() if m and m.group(1).strip() else None


def _tier(latest: float | None, first: float | None) -> str:
    if latest is None:
        return "MONITOR"
    rising = first is not None and first > 0 and latest / first >= RISE_FACTOR
    if latest >= HIGH_PC or (latest >= ELEVATED_PC and rising):
        return "HIGH"
    return "ELEVATED" if latest >= ELEVATED_PC else "MONITOR"


def _tca(t: str) -> datetime | None:
    try:
        return datetime.fromisoformat(t.replace(" ", "T")[:19]).replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def watch_roles(report: dict) -> dict[int, dict]:
    """{norad_id: role} for every object in an UPCOMING debris conjunction; the worst (highest-Pc) conjunction wins."""
    out: dict[int, dict] = {}
    for c in report["conjunctions"]:
        if not c["upcoming"]:
            continue
        for o, role, other in [(d, "debris", c["threatened"]) for d in c["debris"]] + [(c["threatened"], "threatened", c["debris"][0])]:
            nid = int(o["norad_id"])
            if nid not in out or (c["latest_pc"] or 0) > (out[nid]["pc"] or 0):
                out[nid] = {"role": role, "tier": c["tier"], "partner": other["name"], "tca": c["tca"], "pc": c["latest_pc"],
                            "sources": c["sources"]}
    return out


async def watch_objects() -> tuple[list[dict], dict[int, dict]]:
    """For the 3D views: roles from the (hourly-cached) public CDMs and current elements for those objects."""
    from app.live.spacetrack import fetch_cdm_public, fetch_gp, group_events
    roles = watch_roles(analyse(group_events((await fetch_cdm_public())["rows"])))
    return await fetch_gp(list(roles)), roles


def analyse(events: list[dict], now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    rows, sources, targets = [], defaultdict(lambda: {"events": 0, "upcoming": 0, "max_pc": 0.0, "fragments": set()}), defaultdict(list)
    for e in events:
        sides = [e["object_a"], e["object_b"]]
        if not any(o.get("type") == "DEBRIS" for o in sides):
            continue
        # threatened object: the non-debris side; for debris-on-debris, the second object
        other = next((o for o in sides if o.get("type") != "DEBRIS"), sides[1])
        debris = [o for o in sides if o is not other]
        all_debris = [o for o in sides if o.get("type") == "DEBRIS"]
        pcs = [u["pc"] for u in e["history"] if u["pc"] is not None]
        first, latest = (pcs[0], pcs[-1]) if pcs else (None, None)
        t = _tca(e["tca"])
        upcoming = t is None or t > now
        tier = _tier(latest, first)
        srcs = sorted({s for s in (fragmentation_source(o["name"]) for o in all_debris) if s})
        row = {"tca": e["tca"], "upcoming": upcoming, "tier": tier, "debris": debris, "threatened": other,
               "threatened_is_active_payload": other.get("type") == "PAYLOAD", "sources": srcs,
               "latest_pc": latest, "first_pc": first, "pc_trend": None if not first or latest is None else latest / first,
               "latest_min_rng": e["latest_min_rng"], "n_updates": e["n_updates"]}
        rows.append(row)
        for s in srcs:
            src = sources[s]
            src["events"] += 1
            src["upcoming"] += int(upcoming)
            src["max_pc"] = max(src["max_pc"], latest or 0.0)
            src["fragments"].update(o["norad_id"] for o in all_debris if fragmentation_source(o["name"]) == s)
        if other.get("type") == "PAYLOAD":
            targets[(other["norad_id"], other["name"])].append(row)
    rows.sort(key=lambda r: (TIERS.index(r["tier"]), not r["upcoming"], -(r["latest_pc"] or 0)))
    up = [r for r in rows if r["upcoming"]]
    return {
        "rule": {"high_pc": HIGH_PC, "elevated_pc": ELEVATED_PC, "rise_factor": RISE_FACTOR,
                 "note": "VYOMA display tiers on Space-Track's published Pc; not an operational standard."},
        "summary": {"debris_conjunctions": len(rows), "upcoming": len(up),
                    "upcoming_by_tier": {t: sum(r["tier"] == t for r in up) for t in TIERS},
                    "upcoming_threatening_active_payloads": sum(r["threatened_is_active_payload"] for r in up),
                    "distinct_debris_objects": len({o["norad_id"] for r in rows for o in r["debris"] + [r["threatened"]] if o.get("type") == "DEBRIS"})},
        "sources": sorted(({"source": k, "events": v["events"], "upcoming": v["upcoming"], "max_pc": v["max_pc"],
                            "fragments_seen": len(v["fragments"])} for k, v in sources.items()),
                          key=lambda s: (-s["events"], -s["max_pc"])),
        "threatened_payloads": sorted(({"norad_id": k[0], "name": k[1], "events": len(v),
                                        "max_latest_pc": max((r["latest_pc"] or 0) for r in v)} for k, v in targets.items()),
                                      key=lambda p: -p["max_latest_pc"]),
        "conjunctions": rows,
    }
