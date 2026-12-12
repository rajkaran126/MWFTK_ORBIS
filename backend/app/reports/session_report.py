"""Deterministic session report (Phase 10 step 5).

`collect()` gathers a plain-data snapshot of the session; `to_markdown()` renders it. Both are pure functions of their
inputs: the same snapshot (including the given `generated_utc`) always produces byte-identical output, so a report
can be regenerated and checked. Every figure carries its kind: ESTIMATE (SGP4 from published elements), PREDICTION
(SGP4 closest approach, miss distance only), HYPOTHETICAL (digital-twin what-if), or LOG (recorded event).
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

KIND = {
    "ESTIMATE": "SGP4 estimate from published orbital elements (not telemetry)",
    "PREDICTION": "SGP4 closest-approach prediction: miss distance only, no covariance, no collision probability",
    "HYPOTHETICAL": "digital-twin what-if (DOP853 + J2); never commanded to any spacecraft",
    "LOG": "event recorded by the VYOMA server",
}
MAX_EVENTS = 200


def _utc(ts: float | None) -> str | None:
    return None if ts is None else datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def collect(session, monitor, link_status: dict | None, lluvia_status: dict | None) -> dict:
    """Plain-data snapshot of everything the report shows (no rendering, no clock reads)."""
    meta = monitor.meta() if monitor is not None and monitor.entries else None
    sel_entry = monitor.entry(session.live_selected) if meta and session.live_selected is not None else None
    est = monitor.estimate(session.live_selected) if sel_entry else None
    extra = session.live_extra or {}
    return {
        "session": {"session_id": session.session_id, "revision": session.revision, "generation": session.generation,
                    "operating_mode": session.operating_mode},
        "link": link_status,
        "catalogue": None if meta is None else {
            "version": meta["catalogue_version"], "objects": meta["objects"], "classes": meta["classes"],
            "freshness": meta["freshness"], "freshness_rule": meta["freshness_rule"], "loaded_at": meta["loaded_at"],
            "attribution": meta["attribution"]},
        "selected": None if sel_entry is None else {
            "norad_id": sel_entry["norad_id"], "name": sel_entry["name"], "class": sel_entry["class"],
            "element_epoch_utc": sel_entry["element_set"]["epoch_utc"], "epoch_age_days": sel_entry["epoch_age_days"],
            "freshness": sel_entry["freshness"], "estimate": est, "passes": (extra.get("passes") or {}).get("passes")},
        "screening": session.live_screening,
        "inspection": session.live_inspect,
        "whatif": session.live_whatif,
        "lluvia": {"status": lluvia_status, "exchanges": list(getattr(session, "lluvia_log", []))},
        "events": [{k: e.get(k) for k in ("event_id", "kind", "message", "wall_time")} for e in session.events[-MAX_EVENTS:]],
    }


def _f(x, nd=2, unit=""):
    return "n/a" if x is None else f"{x:.{nd}f}{unit}"


def _t(iso: str | None) -> str:
    """ISO timestamp -> 'YYYY-MM-DD HH:MM:SS UTC' (seconds precision)."""
    if not iso:
        return "n/a"
    try:
        t = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
        t = t.replace(tzinfo=timezone.utc) if t.tzinfo is None else t.astimezone(timezone.utc)
        return t.strftime("%Y-%m-%d %H:%M:%S UTC")
    except ValueError:
        return str(iso)


def _md_table(head: list[str], rows: list[list[str]]) -> list[str]:
    esc = lambda c: str(c).replace("|", "\\|").replace("\n", " ")  # noqa: E731
    return ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(esc(c) for c in r) + " |" for r in rows]


def to_markdown(d: dict, generated_utc: str) -> str:
    L: list[str] = []
    s = d["session"]
    L += ["# VYOMA session report", "",
          f"Generated {generated_utc} · session `{s['session_id']}` · revision {s['revision']} · generation {s['generation']} · "
          f"mode `{s['operating_mode']}`", "",
          "**Kinds of figures in this report:**", ""]
    L += [f"- **{k}**: {v}" for k, v in KIND.items()]
    L += ["", "No real spacecraft is commanded by VYOMA. No collision probability is reported for catalogue objects (no covariance).", ""]

    L += ["## 1. Mission Link", ""]
    lk = d.get("link")
    if not lk:
        L += ["Not available.", ""]
    else:
        L += [f"Status: **{lk['state'].replace('_', ' ')}** at revision {lk['revision']} (pairing required: {lk['required']})", ""]
        L += _md_table(["Role", "Online", "Paired", "Acknowledged revision", "Last seen (s)"],
                       [[r.replace("_", " "), v["online"], v["paired"], v["acked_revision"] if v["acked_revision"] is not None else "n/a",
                         v["last_seen_s"] if v["last_seen_s"] is not None else "n/a"] for r, v in lk["roles"].items()])
        L += [""]

    L += ["## 2. Catalogue (ESTIMATE source)", ""]
    c = d.get("catalogue")
    if not c:
        L += ["Live catalogue not loaded.", ""]
    else:
        L += [f"Version `{c['version']}` · {c['objects']} objects · loaded {_utc(c['loaded_at']) or 'n/a'}", "",
              "Classes: " + ", ".join(f"{k} {v}" for k, v in sorted(c["classes"].items())), "",
              "Element freshness: " + ", ".join(f"{k} {v}" for k, v in sorted(c["freshness"].items())) + f" ({c['freshness_rule']})", "",
              "Data attribution:", ""] + [f"- {a['source']}: {a['use']} ({a['terms']})" if isinstance(a, dict) else f"- {a}"
                                          for a in c["attribution"]] + [""]

    L += ["## 3. Selected object (ESTIMATE)", ""]
    sel = d.get("selected")
    if not sel:
        L += ["No object selected.", ""]
    else:
        e = sel.get("estimate") or {}
        L += [f"**{sel['name']}** (NORAD {sel['norad_id']}, {sel['class']}) · elements epoch {_t(sel['element_epoch_utc'])} · "
              f"age {_f(sel['epoch_age_days'])} d ({sel['freshness']})", ""]
        if e:
            L += [f"At {_t(e.get('utc'))}: altitude {_f(e.get('altitude_km'), 1, ' km')}, speed {_f(e.get('speed_km_s'), 3, ' km/s')}, "
                  f"lat {_f(e.get('latitude_deg'), 3, '°')}, lon {_f(e.get('longitude_deg'), 3, '°')}", ""]
        if sel.get("passes"):
            L += ["Passes over the ground station (ESTIMATE):", ""]
            L += _md_table(["Rise", "Peak", "Set", "Max elevation"],
                           [[_t(p["rise_utc"]), _t(p["peak_utc"]), _t(p["set_utc"]), _f(p.get("max_elevation_deg"), 1, "°")] for p in sel["passes"][:10]])
            L += [""]

    L += ["## 4. Screening: upcoming close approaches (PREDICTION)", ""]
    sc = d.get("screening")
    if not sc or not sc.get("events"):
        L += ["No screening run, or no approach under the report threshold.", ""]
    else:
        L += [f"Object NORAD {sc['selected']} against {sc['population']} objects · next {sc['window_hours']} h · "
              f"threshold {sc['report_threshold_km']} km · computed {_t(sc.get('computed_utc'))}", ""]
        L += _md_table(["Object", "NORAD", "Class", "TCA (UTC)", "Miss distance"],
                       [[ev["name"], ev["norad_id"], ev["class"], _t(ev["tca_utc"]), _f(ev["miss_km"], 3, " km")] for ev in sc["events"]])
        L += [""]

    L += ["## 5. Conjunction inspection (PREDICTION)", ""]
    ins = d.get("inspection")
    if not ins or not ins.get("pairs"):
        L += ["No inspection run.", ""]
    else:
        L += [f"Objects {', '.join(str(i) for i in ins['norad_ids'])} · computed {_t(ins.get('computed_utc'))} · method: {ins['method']}", ""]
        L += _md_table(["Pair", "Miss distance", "TCA (UTC)", "Relative speed", "Distance at computation"],
                       [[f"{p['name_a']} / {p['name_b']}", _f(p["miss_km"], 3, " km"), _t(p["tca_utc"]),
                         _f(p["rel_speed_km_s"], 2, " km/s"), _f(p["current_distance_km"], 0, " km")] for p in ins["pairs"]])
        L += ["", f"_{ins['disclaimer']}_", ""]

    L += ["## 6. Hypothetical what-if (HYPOTHETICAL)", ""]
    w = d.get("whatif")
    if not w:
        L += ["No what-if run.", ""]
    else:
        L += [f"{w['id']}: {w['name_primary']} / {w['name_secondary']} · target separation {_f(w.get('target_km'), 1, ' km')}", "",
              f"- SGP4 reference miss: {_f(w['sgp4_reference']['miss_km'], 3, ' km')} at {_t(w['sgp4_reference']['tca_utc'])} (PREDICTION)",
              f"- Twin miss without burn: {_f(w['original']['miss_km'], 3, ' km')} (twin vs SGP4 {_f(w['twin_vs_sgp4_km'], 3, ' km')}; "
              f"{'representative' if w['representative'] else 'NOT representative'})",
              f"- Hypothetical burn: " + (f"{_f(w['dv_m_s'], 4, ' m/s')} RTN {[round(x, 4) for x in w['dv_rtn_m_s']]} at {_t(w['burn_utc'])}"
                                         if w.get("burn_utc") else "none required"),
              f"- Twin miss after burn: {_f((w.get('revised') or {}).get('miss_km'), 3, ' km')}", ""]
        L += _md_table(["Check", "Passed", "Detail"], [[x["constraint"], "yes" if x["passed"] else "NO", x["detail"]] for x in w["constraints"]])
        L += ["", f"_{w['disclaimer']}_", ""]

    L += ["## 7. LLUVIA (assistant)", ""]
    lu = d.get("lluvia") or {}
    st = lu.get("status") or {}
    L += [f"Status: {'available (' + str(st.get('model')) + ')' if st.get('available') else 'unavailable: ' + str(st.get('reason'))}", ""]
    if lu.get("exchanges"):
        for x in lu["exchanges"][-20:]:
            L += [f"- **{x['utc']}** Q: {x['question']}", f"  A: {x['answer']}",
                  f"  Tools: {', '.join(x['tools']) if x['tools'] else 'none'}"]
        L += ["", "_LLUVIA's numbers come only from VYOMA's tools (listed above); it cannot authorise or execute manoeuvres._", ""]
    else:
        L += ["No questions asked in this session.", ""]

    L += [f"## 8. Event log (LOG, last {MAX_EVENTS})", ""]
    ev = d.get("events") or []
    if not ev:
        L += ["No events.", ""]
    else:
        L += _md_table(["#", "UTC", "Kind", "Message"], [[e["event_id"], _utc(e["wall_time"]), e["kind"], e["message"]] for e in ev])
        L += [""]
    L += ["---", "Generated by VYOMA (team MWFTK, STAR FORGE SW-5). Deterministic: the same session data yields the same report.", ""]
    return "\n".join(L)


def to_json(d: dict, generated_utc: str) -> str:
    return json.dumps({"generated_utc": generated_utc, "kinds": KIND, **d}, sort_keys=True, indent=2, default=str)
