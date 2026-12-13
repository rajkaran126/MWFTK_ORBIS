"""LLUVIA tool layer: validated functions an agent (e.g. Gemini Live function calling) may call.

Design rules:
  * Every numeric value returned comes from ORBIS's engines (CelesTrak data, SGP4, the session state). The agent only
    chooses which function to call; it never supplies or alters a computed number.
  * Read-only tools never change state. UI actions run through MissionSession.handle() as ground-station commands,
    so every server-side validation, idempotency rule and audit-log entry applies; they are limited to selection,
    camera tracking and workspace navigation — no manoeuvre, approval or presentation control.
  * Declarations use the JSON-Schema subset accepted by Gemini `functionDeclarations` (and by other LLM tool APIs).
The agent itself (model, prompts, audio) is not part of this module.
"""
from __future__ import annotations

AGENT_NAME = "LLUVIA"  # the ORBIS conversational agent (Gemini function calling / Gemini Live, Phase 10 steps 3-4)

import uuid
from datetime import datetime, timezone

from app.live.classify import CLASSES
from app.schemas.mission import Command

GEV_COMMIT = "c4c9ecc3c5ad6a9338bcd416d03473fb12fa6e11"
WORKSPACE_PAGES = ("live", "overview", "cdm", "current-cdm", "prediction", "decision", "digital-twin", "analytics", "logs", "settings")

PROVENANCE = {
    "published_orbital_elements": "Element sets exactly as published by CelesTrak (OMM JSON / TLE), with their epoch.",
    "propagated_estimate": "Position/velocity computed by ORBIS with SGP4 from published elements at a UTC instant. An estimate, not an observation.",
    "public_telemetry": "Values received directly from NASA's public ISSLive feed (ISS only, opt-in).",
    "historical_cdm": "ESA Kelvins conjunction data messages used to train and evaluate the risk models (2019 release).",
    "authorized_current_cdm": "Current public CDMs from Space-Track.org (class cdm_public, account required): TCA, miss distance, Pc and object names as published. Shown as received, never fed to the Kelvins-trained models; no covariance is included.",
    "hypothetical_simulation": "Practice copies (built from real orbit data) and digital-twin manoeuvre candidates. Never applied to real spacecraft.",
}


class ToolError(ValueError):
    pass


def _obj(props: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or []}


DECLARATIONS = [
    {"name": "get_catalogue", "kind": "read",
     "description": "Search the live public spacecraft catalogue (CelesTrak). Returns identifiers, class, element-set version and freshness.",
     "parameters": _obj({"query": {"type": "string", "description": "name, NORAD number or COSPAR id; empty for all"},
                         "spacecraft_class": {"type": "string", "enum": list(CLASSES)},
                         "limit": {"type": "integer", "description": "1-100, default 20"}})},
    {"name": "identify_spacecraft", "kind": "read",
     "description": "Resolve a spoken or written spacecraft name/number to catalogue entries, best match first.",
     "parameters": _obj({"query": {"type": "string"}}, ["query"])},
    {"name": "get_estimated_state", "kind": "read",
     "description": "SGP4-estimated position, velocity, latitude, longitude, altitude and speed of a catalogued object now (UTC).",
     "parameters": _obj({"norad_id": {"type": "integer"}}, ["norad_id"])},
    {"name": "get_data_freshness", "kind": "read",
     "description": "Age of the published elements (one object) or of the whole catalogue and its provider feeds.",
     "parameters": _obj({"norad_id": {"type": "integer", "description": "omit for the whole catalogue"}})},
    {"name": "get_public_telemetry", "kind": "read",
     "description": "Directly received public telemetry for an object, if any exists (currently ISS joint angles only).",
     "parameters": _obj({"norad_id": {"type": "integer"}}, ["norad_id"])},
    {"name": "get_data_provenance", "kind": "read",
     "description": "Explain the kinds of data ORBIS shows, their sources, licences and what is NOT available.",
     "parameters": _obj({})},
    {"name": "get_nearest_objects", "kind": "read",
     "description": "Catalogued objects nearest to a spacecraft right now (instantaneous distance and relative speed; KD-tree over SGP4 estimates). Not a conjunction assessment.",
     "parameters": _obj({"norad_id": {"type": "integer"}}, ["norad_id"])},
    {"name": "get_closest_approach", "kind": "read",
     "description": "Predicted closest approach (miss distance, time of closest approach, relative speed) between every pair of 2-4 catalogued objects over the next 24 h, from SGP4. Miss distance only: no covariance, so no collision probability.",
     "parameters": _obj({"norad_ids": {"type": "array", "items": {"type": "integer"}, "description": "2-4 NORAD numbers"}}, ["norad_ids"])},
    {"name": "get_current_conjunctions", "kind": "read",
     "description": "Current public conjunctions from Space-Track (cdm_public, cached; last few days) with debris detection: threat tier, threatened object, fragmentation source, published Pc and its trend. Pc values are Space-Track's published numbers.",
     "parameters": _obj({"query": {"type": "string", "description": "object name or NORAD number to filter by; empty for all"},
                         "debris_only": {"type": "boolean", "description": "only conjunctions involving debris (default true)"},
                         "limit": {"type": "integer", "description": "1-20, default 8"}})},
    {"name": "get_website_guide", "kind": "read",
     "description": "The ORBIS user guide: how to use every page, panel, button and feature of both screens (Simulator and Ground Station), pairing, the assistant, close approaches, the avoidance planner, fuel used, a glossary of terms and troubleshooting. Call it for ANY question about the website. Empty topic returns the overview, the getting-started steps and the list of topics.",
     "parameters": _obj({"topic": {"type": "string", "description": "a few words, e.g. 'pairing', 'run a prediction', 'digital twin', 'what is TCA', 'disconnected'"}})},
    {"name": "select_spacecraft", "kind": "action",
     "description": "Select a catalogued spacecraft on both laptops (live monitoring).",
     "parameters": _obj({"norad_id": {"type": "integer"}}, ["norad_id"])},
    {"name": "track_spacecraft_camera", "kind": "action",
     "description": "Select a spacecraft and point the simulator's camera to follow it (live monitoring mode only).",
     "parameters": _obj({"norad_id": {"type": "integer"}}, ["norad_id"])},
    {"name": "navigate_workspace", "kind": "action",
     "description": "Open a ground-station workspace page on the ground-station laptop(s).",
     "parameters": _obj({"page": {"type": "string", "enum": list(WORKSPACE_PAGES)}}, ["page"])},
    {"name": "get_device_connection_status", "kind": "read",
     "description": "Online/offline/degraded connection status for the Space Simulator and Ground Station laptops.",
     "parameters": _obj({})},
    {"name": "get_mission_network_status", "kind": "read",
     "description": "Mission Link network report: mission state, device counts, heartbeat thresholds, latency and network quality.",
     "parameters": _obj({})},
    {"name": "get_synchronization_status", "kind": "read",
     "description": "Whether both laptops are synchronized on the same mission revision and generation, plus revision lag.",
     "parameters": _obj({})},
    {"name": "get_device_latency", "kind": "read",
     "description": "Measured round-trip latency (latest, p50, p95) and estimated clock offset for connected devices.",
     "parameters": _obj({})},
    {"name": "get_current_state_revision", "kind": "read",
     "description": "Current authoritative mission session id, generation, operating mode, scenario and state revision.",
     "parameters": _obj({})},
    {"name": "get_presentation_readiness", "kind": "read",
     "description": "Presentation preflight checklist showing which mandatory and optional requirements are ready.",
     "parameters": _obj({})},
    {"name": "get_connection_history", "kind": "read",
     "description": "Recent Mission Link connection, pairing, heartbeat degradation and timeout events.",
     "parameters": _obj({"limit": {"type": "integer", "description": "1-100, default 20"}})},
    {"name": "get_server_health", "kind": "read",
     "description": "Health summary of the authoritative backend, active session and connected Mission Link peers.",
     "parameters": _obj({})},
]
BY_NAME = {d["name"]: d for d in DECLARATIONS}


def gemini_function_declarations() -> list[dict]:
    """Declarations without ORBIS's private `kind` field, ready for a Gemini `tools=[{functionDeclarations: ...}]`."""
    return [{k: v for k, v in d.items() if k != "kind"} for d in DECLARATIONS]


def _validate(name: str, args: dict) -> dict:
    d = BY_NAME.get(name)
    if d is None:
        raise ToolError(f"unknown tool '{name}'")
    if not isinstance(args, dict):
        raise ToolError("arguments must be an object")
    props, req = d["parameters"]["properties"], d["parameters"]["required"]
    extra = set(args) - set(props)
    if extra:
        raise ToolError(f"unexpected arguments: {sorted(extra)}")
    for r in req:
        if r not in args:
            raise ToolError(f"missing argument '{r}'")
    for k, v in args.items():
        spec = props[k]
        if spec["type"] == "integer" and (not isinstance(v, int) or isinstance(v, bool)):
            raise ToolError(f"'{k}' must be an integer")
        if spec["type"] == "string" and not isinstance(v, str):
            raise ToolError(f"'{k}' must be a string")
        if spec["type"] == "array" and (not isinstance(v, list) or not all(isinstance(x, int) and not isinstance(x, bool) for x in v)):
            raise ToolError(f"'{k}' must be a list of integers")
        if "enum" in spec and v not in spec["enum"]:
            raise ToolError(f"'{k}' must be one of {spec['enum']}")
    return args


def _brief(e: dict) -> dict:
    return {"norad_id": e["norad_id"], "name": e["name"], "class": e["class"], "cospar_id": e["cospar_id"],
            "element_set_version": e["element_set"]["version"], "epoch_age_days": e["epoch_age_days"], "freshness": e["freshness"]}


def run_tool(name: str, args: dict, session, monitor, link=None) -> tuple[dict, list[tuple[str, dict]]]:
    """Execute a tool. Returns (result, events_to_broadcast)."""
    args = _validate(name, args or {})
    kind = BY_NAME[name]["kind"]
    if kind == "read":
        return {"tool": name, "kind": "read", "result": _read(name, args, monitor, session=session, link=link),
                "computed_by": "ORBIS engines (not generated by a language model)"}, []
    return _action(name, args, session, monitor)


def _need(monitor):
    if monitor is None or not monitor.entries:
        raise ToolError("live catalogue not loaded")


def _read(name, a, monitor, session=None, link=None):
    if name in ("get_device_connection_status", "get_mission_network_status", "get_synchronization_status",
                "get_device_latency", "get_current_state_revision", "get_presentation_readiness",
                "get_connection_history", "get_server_health"):
        if name == "get_current_state_revision":
            if session is None:
                raise ToolError("mission session unavailable")
            return {
                "mission_id": session.session_id,
                "generation": session.generation,
                "revision": session.revision,
                "operating_mode": session.operating_mode,
                "scenario_id": session.scenario.scenario_id if session.scenario else None,
            }
        if link is None:
            raise ToolError("Mission Link unavailable")
        rev = session.revision if session is not None else 0
        gen = session.generation if session is not None else None
        st = link.status(rev, generation=gen)
        if name == "get_device_connection_status":
            return {"mission_state": st["mission_state"], "connected_count": st["connected_count"],
                    "roles": {r: {k: st["roles"][r][k] for k in ("online", "paired", "connection_state", "sync_state", "last_seen_s")}
                              for r in ("simulator", "ground_station")}}
        if name == "get_mission_network_status":
            return link.network_report(rev, generation=gen)
        if name == "get_synchronization_status":
            return {"state": st["state"], "mission_state": st["mission_state"], "revision": rev, "generation": gen,
                    "all_systems_go": st["all_systems_go"],
                    "roles": {r: {k: st["roles"][r][k] for k in ("online", "sync_state", "acked_revision", "applied_revision", "revision_lag")}
                              for r in ("simulator", "ground_station")}}
        if name == "get_device_latency":
            return {"roles": {r: {k: st["roles"][r][k] for k in ("online", "rtt_ms", "rtt_p50_ms", "rtt_p95_ms", "clock_offset_ms", "clock_offset_note", "network_quality")}
                              for r in ("simulator", "ground_station")}}
        if name == "get_presentation_readiness":
            if session is None:
                raise ToolError("mission session unavailable")
            return link.readiness(session, monitor=monitor)
        if name == "get_connection_history":
            lim = a.get("limit", 20)
            if not 1 <= lim <= 100:
                raise ToolError("'limit' must be 1-100")
            return {"events": link.history(lim)}
        if name == "get_server_health":
            return {"status": "ok", "session_id": session.session_id if session else None,
                    "revision": rev, "generation": gen, "mission_state": st["mission_state"],
                    "connected_count": st["connected_count"], "server_time": st["server_time"]}
    if name == "get_data_provenance":
        return {"kinds": PROVENANCE, "attribution": monitor.meta()["attribution"] if monitor else [],
                "integration": f"God's Eye View components adapted at commit {GEV_COMMIT} (MIT)",
                "not_available": ["covariance for current CDMs", "collision probability computed by ORBIS for catalogue objects"]}
    if name == "get_current_conjunctions":
        return _current_conjunctions(a)
    if name == "get_website_guide":
        from app.agent.guide import lookup
        return lookup(str(a.get("topic", "")))
    _need(monitor)
    if name == "get_catalogue":
        lim = a.get("limit", 20)
        if not 1 <= lim <= 100:
            raise ToolError("'limit' must be 1-100")
        rows = monitor.search(a.get("query", ""), a.get("spacecraft_class"), lim + 1)
        return {"catalogue_version": monitor.version, "count": min(len(rows), lim), "truncated": len(rows) > lim,
                "objects": [_brief(e) for e in rows[:lim]], "provenance": "published_orbital_elements"}
    if name == "identify_spacecraft":
        q = a["query"].strip()
        if not q:
            raise ToolError("'query' is empty")
        exact = [e for e in monitor.entries if str(e["norad_id"]) == q or e["name"].lower() == q.lower()
                 or (e["cospar_id"] or "").lower() == q.lower()]
        starts = [e for e in monitor.entries if e["name"].lower().startswith(q.lower()) and e not in exact]
        contains = [e for e in monitor.entries if q.lower() in e["name"].lower() and e not in exact and e not in starts]
        hits = (exact + starts + contains)[:5]
        return {"query": q, "matches": [_brief(e) for e in hits], "match_found": bool(hits)}
    if name == "get_closest_approach":
        from app.live.proximity import inspect
        ids = list(dict.fromkeys(a["norad_ids"]))
        if not 2 <= len(ids) <= 4:
            raise ToolError("give 2-4 distinct NORAD numbers")
        missing = [i for i in ids if monitor.entry(i) is None]
        if missing:
            raise ToolError(f"not in the live catalogue: {missing}")
        r = inspect(monitor, ids)
        return {"pairs": [{k: p[k] for k in ("a", "b", "name_a", "name_b", "miss_km", "tca_utc", "rel_speed_km_s", "current_distance_km")}
                          for p in r["pairs"]], "method": r["method"], "disclaimer": r["disclaimer"]}
    nid = a.get("norad_id")
    if nid is not None and monitor.entry(nid) is None:
        raise ToolError(f"NORAD {nid} is not in the live catalogue")
    if name == "get_estimated_state":
        monitor.compute(datetime.now(timezone.utc))
        return monitor.estimate(nid)
    if name == "get_nearest_objects":
        from app.live.proximity import nearest
        monitor.compute(datetime.now(timezone.utc))
        return {"norad_id": nid, "nearest": nearest(monitor, nid), "note": "instantaneous separation now, not a conjunction assessment"}
    if name == "get_data_freshness":
        if nid is None:
            m = monitor.meta()
            return {k: m[k] for k in ("catalogue_version", "objects", "freshness", "freshness_rule", "feeds", "provider", "loaded_at")}
        e = monitor.entry(nid)
        return {"norad_id": nid, "element_set": e["element_set"], "epoch_age_days": e["epoch_age_days"], "freshness": e["freshness"]}
    if name == "get_public_telemetry":
        if nid != 25544:
            return {"norad_id": nid, "available": False, "detail": "No public telemetry feed is integrated for this object; "
                    "only SGP4 estimates from published elements are available."}
        return {"norad_id": nid, "available": monitor.iss.status() == "live", **monitor.iss.snapshot()}
    raise ToolError(name)


def _action(name, a, session, monitor):
    def cmd(type_, **payload):
        c = Command(type=type_, command_id=f"agent-{uuid.uuid4().hex[:16]}", session_id=session.session_id, payload=payload)
        ok, ack, ev = session.handle(c, "ground_station")
        if not ok:
            raise ToolError(ack["reason"])
        return ev

    events: list = []
    if name in ("select_spacecraft", "track_spacecraft_camera"):
        _need(monitor)
        if session.operating_mode != "live_monitoring":
            raise ToolError("switch the workspace to live monitoring first (operator action)")
        events += cmd("LIVE_SELECT", norad_id=a["norad_id"])
        if name == "track_spacecraft_camera":
            events += cmd("REQUEST_CAMERA", mode="follow")  # the simulator turns this into Globe tracking
        return {"tool": name, "kind": "action", "done": True, "selected": a["norad_id"]}, events
    if name == "navigate_workspace":
        session.log("UI_NAVIGATE", f"Agent opened workspace page: {a['page']}")
        return {"tool": name, "kind": "action", "done": True, "page": a["page"]}, [("UI_NAVIGATE", {"page": a["page"], "source": "agent"})]
    raise ToolError(name)


def _current_conjunctions(a: dict) -> dict:
    """Read the cached Space-Track public CDMs (no network call here) and run debris detection on them."""
    from app.live.debris import analyse
    from app.live.spacetrack import _read_cache, group_events
    lim = a.get("limit", 8)
    if not 1 <= lim <= 20:
        raise ToolError("'limit' must be 1-20")
    cached = _read_cache()
    if not cached:
        raise ToolError("no Space-Track data cached yet (open the Current Conjunctions page or check the credentials)")
    ev = group_events(cached["rows"])
    deb = analyse(ev)
    q = str(a.get("query", "")).strip().upper()
    match = lambda objs: not q or any(q in str(o.get("name", "")).upper() or q == str(o.get("norad_id")) for o in objs)
    if a.get("debris_only", True):
        rows = [{k: c[k] for k in ("tier", "upcoming", "tca", "debris", "threatened", "sources", "latest_pc", "pc_trend", "latest_min_rng")}
                for c in deb["conjunctions"] if match(c["debris"] + [c["threatened"]])]
    else:
        rows = [{k: e[k] for k in ("object_a", "object_b", "tca", "latest_pc", "max_pc", "latest_min_rng", "n_updates", "involves_debris")}
                for e in ev if match([e["object_a"], e["object_b"]])]
    return {"source": "Space-Track.org cdm_public (published values)", "fetched_utc_epoch": cached["fetched_utc_epoch"],
            "debris_summary": deb["summary"], "top_breakup_sources": deb["sources"][:5], "tier_rule": deb["rule"],
            "count": len(rows), "truncated": len(rows) > lim, "conjunctions": rows[:lim],
            "units": {"latest_min_rng": "metres (inferred from the values)", "latest_pc": "probability (Space-Track)"},
            "provenance": "authorized_current_cdm"}
