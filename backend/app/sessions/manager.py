"""Authoritative mission session: the ONE simulation state both laptops consume.

Concurrency model: everything runs on the single asyncio event loop of one FastAPI worker, and
command handling / ticking are synchronous functions, so each command is applied atomically
between ticks. If more workers are ever added, this must move to a dedicated simulation service.

Counters:
    seq         every broadcast event (clients drop seq <= last seen: out-of-order/duplicates)
    revision    every authoritative state change caused by a command or scheduled event
    generation  every scenario load / reset / seek — invalidates pending candidates & approvals
"""
from __future__ import annotations

import hmac
import math
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Callable, Literal

from app.core.config import get_settings
from app.decision_engine.policy import POLICY, decide
from app.presentation import director
from app.digital_twin.twin import fingerprint, rtn_to_eci, simulate_candidate
from app.orbital_physics.collision_probability import collision_probability
from app.orbital_physics.conjunction import find_tca
from app.orbital_physics.earth import gmst_rad, jd_from_iso, moon_eci_km, sun_unit_eci
from app.orbital_physics.twobody import add, norm, orbital_summary, propagate, sub
from app.schemas.mission import Command
from app.simulation.clock import ALLOWED_SCALES, SimClock
from app.simulation.scenarios import DEFAULT_SCENARIO, SANDBOX_ID, SANDBOX_LIMITS, SCENARIOS, Scenario, sandbox_scenario

ClientRole = Literal["simulator", "ground_station", "home", "observer"]

# Which connection roles may issue which commands. Operator authority = ground station.
OPERATOR_COMMANDS = {"PLAY", "PAUSE", "SET_TIME_SCALE", "LOAD_SCENARIO", "RESET_SCENARIO", "SEEK_SIMULATION", "REQUEST_CAMERA",
                     "ASSESS_DECISION", "SIMULATE_CANDIDATE", "APPROVE_MANOEUVRE", "REJECT_MANOEUVRE",
                     "PAUSE_PRESENTATION", "RESUME_PRESENTATION", "NEXT_PRESENTATION_STAGE", "EXIT_PRESENTATION",
                     "SET_OPERATING_MODE", "BUILD_COUNTERFACTUALS"}
PRESENTATION_COMMANDS = {"PAUSE_PRESENTATION", "RESUME_PRESENTATION", "NEXT_PRESENTATION_STAGE", "EXIT_PRESENTATION"}
CAMERA_MODES = {"global", "network", "follow", "conjunction", "comparison", "execution", "free", "cinematic", "live_follow"}
OPERATING_MODES = ("simulation", "live_monitoring")
# Hypothetical manoeuvre experimentation never touches actual spacecraft monitoring:
SIMULATION_ONLY = {"SIMULATE_CANDIDATE", "APPROVE_MANOEUVRE", "ASSESS_DECISION", "BUILD_COUNTERFACTUALS"}
ANY_CONTROL_ROLE = {"SELECT_OBJECT", "SELECT_CONJUNCTION", "LIVE_SELECT", "SELECT_BRANCH"}
# Defined in the protocol, implemented in later phases. Rejected honestly until then.
NOT_YET: dict[str, str] = {}  # every protocol command is implemented (START_PRESENTATION is async: websocket layer)
TRAJECTORY_SAMPLES = 180
MAX_CANDIDATES = 24


@dataclass
class ClientInfo:
    client_id: str
    role: ClientRole
    connected_at: float


@dataclass
class TrackedObject:
    object_id: str
    name: str
    role: str
    model: str
    ref_time: float  # sim time at which (r_ref, v_ref) is valid
    r_ref: tuple
    v_ref: tuple
    r: tuple = (0.0, 0.0, 0.0)
    v: tuple = (0.0, 0.0, 0.0)

    def at(self, t: float):
        return propagate(self.r_ref, self.v_ref, t - self.ref_time)


@dataclass(order=True)
class ScheduledAction:
    """Applied at exactly sim_time, even during accelerated playback (used by Phase 06 manoeuvres)."""
    sim_time: float
    action_id: str = field(compare=False)
    apply: Callable[["MissionSession"], dict] = field(compare=False)


class CommandError(Exception):
    pass


@dataclass
class MissionSession:
    session_id: str
    generation: int = 1
    revision: int = 0
    seq: int = 0
    created_at: float = field(default_factory=time.time)
    clients: dict[str, ClientInfo] = field(default_factory=dict)
    clock: SimClock = field(default_factory=SimClock)
    scenario: Scenario | None = None
    objects: dict[str, TrackedObject] = field(default_factory=dict)
    trajectories: dict[str, list] = field(default_factory=dict)
    selected_object: str | None = None
    conjunction: dict | None = None
    camera_request: dict | None = None
    predictions: list = field(default_factory=list)  # summaries of genuine model predictions (most recent 20)
    _event_seq: int = 0
    _unsent: list = field(default_factory=list)
    _persist: list = field(default_factory=list)  # log entries not yet saved to Supabase
    selected_conjunction: str | None = None
    schedule: list[ScheduledAction] = field(default_factory=list)
    events: list[dict] = field(default_factory=list)
    _processed: OrderedDict = field(default_factory=OrderedDict)
    # Phase 06 — decisions, digital-twin candidates, simulated executions
    decisions: list = field(default_factory=list)
    candidates: OrderedDict = field(default_factory=OrderedDict)
    manoeuvres: list = field(default_factory=list)
    dv_used_m_s: float = 0.0
    models_ready: Callable[[], bool] = lambda: False
    presentation: dict = field(default_factory=director.idle)
    # Live monitoring (public data). Separate from the simulation branch: own UTC clock, own objects.
    operating_mode: str = "simulation"
    live_selected: int | None = None
    live_track: list = field(default_factory=list)
    live_extra: dict = field(default_factory=dict)      # ground track + passes for the selection
    live_screening: dict | None = None
    live_inspect: dict | None = None
    live_whatif: dict | None = None
    lluvia_log: list = field(default_factory=list)  # recent LLUVIA exchanges (question, answer, tool trace) for reports
    live_monitor: object = None
    sandbox: Scenario | None = None  # judges' sandbox scenario (copy of a real satellite + a user-placed object)
    # Phase 09 — optimisation report, counterfactual branch set, synchronised branch selection
    optimization: dict | None = None
    counterfactuals: dict | None = None
    selected_branch: str | None = None
    screening: dict | None = None
    screen_objects: list = field(default_factory=list)  # flagged synthetic secondary objects (positions broadcast)

    # ---------------------------------------------------------------- scenario / physics
    def load_scenario(self, scenario_id: str) -> None:
        sc = self.sandbox if scenario_id == SANDBOX_ID else SCENARIOS.get(scenario_id)
        if sc is None:
            raise CommandError(f"unknown scenario '{scenario_id}'")
        self.scenario = sc
        self.objects = {
            o.object_id: TrackedObject(o.object_id, o.name, o.role, o.model, 0.0, o.r0_km, o.v0_km_s)
            for o in sc.objects
        }
        self.clock = SimClock(sim_time=0.0, time_scale=self.clock.time_scale, running=False, duration=sc.duration_s)
        self.selected_object = sc.objects[0].object_id
        self.schedule.clear()
        self._invalidate_candidates("scenario loaded")
        self.screening, self.screen_objects, self.counterfactuals, self.selected_branch, self.optimization = None, [], None, None, None
        self.dv_used_m_s = 0.0
        self._recompute_trajectories()
        self._update_states()
        self.assess_conjunction()
        self._decide(None)

    def assess_conjunction(self) -> dict | None:
        """Refined closest approach between primary and secondary over the remaining scenario window."""
        prim = [o for o in self.objects.values() if o.role == "primary"]
        sec = [o for o in self.objects.values() if o.role == "secondary"]
        if not prim or not sec or self.scenario is None:
            self.conjunction = None
            return None
        p, s = prim[0], sec[0]
        t0, t1 = self.clock.sim_time, self.scenario.duration_s
        res = find_tca(p.at, s.at, t0, t1)
        n = 240  # range-vs-time profile for the ground station chart (same two-body states)
        res["range_profile"] = [[round(t0 + (t1 - t0) * i / n, 2),
                                 round(norm(sub(s.at(t0 + (t1 - t0) * i / n)[0], p.at(t0 + (t1 - t0) * i / n)[0])), 4)]
                                for i in range(n + 1)]
        cov = self.scenario.covariance
        pc = None if cov is None else collision_probability(
            res["r_primary_km"], p.at(res["tca_s"])[1], res["r_secondary_km"], s.at(res["tca_s"])[1],
            cov["primary_sigma_rtn_km"], cov["secondary_sigma_rtn_km"], cov["hard_body_radius_km"])
        self.conjunction = {"conjunction_id": f"{self.scenario.scenario_id}-C1", "primary": p.object_id,
                            "secondary": s.object_id, **res, "provenance": "synthetic_scenario",
                            "collision_probability": None if pc is None else pc["value"],
                            "collision_probability_method": None if pc is None else pc["method"],
                            "collision_probability_note": (pc["note"] if pc else
                                "Collision probability unavailable — insufficient physical inputs (no covariance or object-size information).")}
        self.selected_conjunction = self.conjunction["conjunction_id"]
        return self.conjunction

    def _recompute_trajectories(self) -> None:
        """One orbital period of each object's CURRENT authoritative orbit (for rendering)."""
        self.trajectories = {}
        for o in self.objects.values():
            r, v = o.at(self.clock.sim_time)
            period = orbital_summary(r, v)["period_s"] or 6000.0
            pts = []
            for i in range(TRAJECTORY_SAMPLES + 1):
                rr, _ = propagate(r, v, period * i / TRAJECTORY_SAMPLES)
                pts.append([round(c, 3) for c in rr])
            self.trajectories[o.object_id] = pts

    def _update_states(self) -> None:
        for o in self.objects.values():
            o.r, o.v = o.at(self.clock.sim_time)

    def advance(self, wall_dt: float) -> list[dict]:
        """Advance the shared clock; apply scheduled actions in time order (never skipped)."""
        target = self.clock.target_after(wall_dt)
        fired: list[dict] = []
        while self.schedule and self.schedule[0].sim_time <= target:
            act = self.schedule.pop(0)
            self.clock.sim_time = act.sim_time
            self._update_states()
            fired.append(act.apply(self))
            self.revision += 1
        self.clock.sim_time = target
        if self.clock.duration is not None and target >= self.clock.duration and self.clock.running:
            self.clock.running = False
            fired.append(self.log("SIMULATION_END", "Scenario end reached; clock paused."))
        self._update_states()
        return fired

    # ---------------------------------------------------------------- serialisation
    def presence(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for c in self.clients.values():
            counts[c.role] = counts.get(c.role, 0) + 1
        return counts

    def orientation(self) -> dict:
        """Earth rotation angle and Sun direction at the current sim time (shared by all renderers)."""
        if self.scenario is None:
            return {}
        jd = jd_from_iso(self.scenario.epoch_utc, self.clock.sim_time)
        return {"gmst_rad": round(gmst_rad(jd), 7), "sun_eci": [round(c, 6) for c in sun_unit_eci(jd)],
                "moon_eci_km": [round(c, 1) for c in moon_eci_km(jd)]}

    def state_payload(self) -> dict:
        return {
            "clock": self.clock.to_dict(),
            **self.orientation(),
            "objects": [
                {"object_id": o.object_id, "r_km": [round(c, 4) for c in o.r], "v_km_s": [round(c, 6) for c in o.v]}
                for o in self.objects.values()
            ],
            "secondary_objects": [
                {"object_id": so["id"], "r_km": [round(c, 3) for c in propagate(so["r0"], so["v0"], self.clock.sim_time)[0]]}
                for so in self.screen_objects
            ],
        }

    def snapshot(self) -> dict:
        sc = self.scenario
        return {
            "session_id": self.session_id,
            "generation": self.generation,
            "revision": self.revision,
            "seq": self.seq,
            "created_at": self.created_at,
            "presence": self.presence(),
            "frame": {"name": "ECI (J2000 axes)", "position_unit": "km", "velocity_unit": "km/s", "time": "s since epoch"},
            "scenario": None if sc is None else {
                "scenario_id": sc.scenario_id, "name": sc.name, "category": sc.category,
                "description": sc.description, "epoch_utc": sc.epoch_utc, "duration_s": sc.duration_s,
                "design_tca_s": sc.design_tca_s, "design_miss_km": sc.design_miss_km,
                "provenance": sc.provenance, "notes": sc.notes, "covariance": sc.covariance,
            },
            "scenarios": [{"scenario_id": s.scenario_id, "name": s.name, "category": s.category} for s in SCENARIOS.values()],
            "objects_meta": [
                {"object_id": o.object_id, "name": o.name, "role": o.role, "model": o.model,
                 "summary": orbital_summary(o.r, o.v)}
                for o in self.objects.values()
            ],
            "trajectories": self.trajectories,
            "selected_object": self.selected_object,
            "conjunction": self.conjunction,
            "camera_request": self.camera_request,
            "predictions": self.predictions,
            "selected_conjunction": self.selected_conjunction,
            "events": self.events[-50:],
            **self.decision_state(),
            "presentation": director.public(self.presentation),
            "operating_mode": self.operating_mode,
            "live": self.live_snapshot(),
            **self.state_payload(),
        }

    def _log_conjunction(self) -> None:
        c = self.conjunction
        if c:
            self.log("CONJUNCTION_DETECTED", f"{c['primary']} / {c['secondary']}: miss {c['miss_km']:.3f} km at "
                     f"T+{c['tca_s']:.1f}s, relative speed {c['rel_speed_km_s']:.2f} km/s", conjunction_id=c["conjunction_id"])

    def log(self, kind: str, message: str, **ref) -> dict:
        self._event_seq += 1
        e = {"event_id": self._event_seq, "kind": kind, "message": message, "wall_time": time.time(),
             "sim_time": self.clock.sim_time, "generation": self.generation,
             "scenario_id": self.scenario.scenario_id if self.scenario else None, **ref}
        self.events.append(e)
        del self.events[:-2000]
        self._unsent.append(e)
        self._persist.append(e)
        del self._persist[:-2000]
        return e

    def drain_events(self) -> list[dict]:
        """Log entries not yet broadcast (sent as EVENT_LOGGED so every client's log stays live)."""
        out, self._unsent = self._unsent, []
        return out

    # ---------------------------------------------------------------- commands
    def handle(self, cmd: Command, role: ClientRole) -> tuple[bool, dict, list[tuple[str, dict]]]:
        """Validate + apply a command. Returns (accepted, ack_payload, events_to_broadcast).
        Idempotent: a repeated command_id returns the original outcome and changes nothing."""
        if cmd.command_id in self._processed:
            accepted, payload = self._processed[cmd.command_id]
            return accepted, {**payload, "duplicate": True}, []
        try:
            events = self._apply(cmd, role)
            result = (True, {"command_id": cmd.command_id, "type": cmd.type, "revision": self.revision,
                             "generation": self.generation})
        except CommandError as exc:
            events = []
            result = (False, {"command_id": cmd.command_id, "type": cmd.type, "reason": str(exc)})
        self._processed[cmd.command_id] = result
        while len(self._processed) > 2000:
            self._processed.popitem(last=False)
        return result[0], dict(result[1]), events

    def _apply(self, cmd: Command, role: ClientRole) -> list[tuple[str, dict]]:
        if cmd.session_id != self.session_id:
            raise CommandError("session mismatch")
        if cmd.type in NOT_YET:
            raise CommandError(f"{cmd.type} is not available yet ({NOT_YET[cmd.type]})")
        back_to_live = (cmd.type == "SET_OPERATING_MODE" and cmd.payload.get("mode") == "live_monitoring" and role == "simulator"
                        and self.scenario is not None and self.scenario.provenance == "sandbox_scenario")
        if cmd.type in OPERATOR_COMMANDS and role != "ground_station" and not back_to_live:  # the Simulator may leave its sandbox
            raise CommandError(f"{cmd.type} requires the ground-station operator role")
        if cmd.type in ANY_CONTROL_ROLE and role not in ("ground_station", "simulator"):
            raise CommandError(f"{cmd.type} requires a simulator or ground-station client")
        if cmd.generation is not None and cmd.generation != self.generation:
            raise CommandError(f"stale generation {cmd.generation} (current {self.generation})")
        if cmd.expected_revision is not None and cmd.expected_revision != self.revision:
            raise CommandError(f"stale revision {cmd.expected_revision} (current {self.revision})")

        p, c = cmd.payload, self.clock
        if self.presentation.get("active") and cmd.type in ("LOAD_SCENARIO", "RESET_SCENARIO", "SEEK_SIMULATION"):
            raise CommandError("a presentation is running — exit or restart the presentation first")
        if cmd.type in SIMULATION_ONLY and self.operating_mode != "simulation":
            raise CommandError(f"{cmd.type} works on synthetic scenarios only — switch to Simulation mode "
                               "(hypothetical manoeuvres are kept separate from live spacecraft monitoring)")
        if cmd.type in ("SET_OPERATING_MODE", "LIVE_SELECT"):
            return self._live_command(cmd)
        if cmd.type == "LOAD_SANDBOX":
            return self._load_sandbox(cmd, role)
        if cmd.type in ("BUILD_COUNTERFACTUALS", "SELECT_BRANCH"):
            return self._branch_command(cmd)
        if cmd.type in PRESENTATION_COMMANDS:
            try:
                return director.command(self, cmd.type)
            except ValueError as exc:
                raise CommandError(str(exc))
        if cmd.type == "PLAY":
            if self.scenario is None:
                raise CommandError("no scenario loaded")
            if c.duration is not None and c.sim_time >= c.duration:
                raise CommandError("scenario has ended; seek or reset first")
            c.running = True
        elif cmd.type == "PAUSE":
            c.running = False
        elif cmd.type == "SET_TIME_SCALE":
            scale = p.get("time_scale")
            if scale not in ALLOWED_SCALES:
                raise CommandError(f"time_scale must be one of {list(ALLOWED_SCALES)}")
            c.time_scale = int(scale)
        elif cmd.type in ("LOAD_SCENARIO", "RESET_SCENARIO"):
            if cmd.type == "RESET_SCENARIO" and self.scenario is None:
                raise CommandError("no practice scenario loaded: place an object with the Collision sandbox first")
            sid = p.get("scenario_id") if cmd.type == "LOAD_SCENARIO" else (self.scenario.scenario_id if self.scenario else DEFAULT_SCENARIO)
            self.load_scenario(str(sid))
            self.generation += 1
            self.decisions[-1]["generation"] = self.generation
            self.revision += 1
            kind = "SCENARIO_CHANGED" if cmd.type == "LOAD_SCENARIO" else "SIMULATION_RESET"
            self.log(kind, f"{'Loaded' if kind == 'SCENARIO_CHANGED' else 'Reset'} {self.scenario.name}",
                     command_id=cmd.command_id)
            self._log_conjunction()
            return [(kind, self.snapshot())]
        elif cmd.type == "SEEK_SIMULATION":
            t = p.get("sim_time")
            if not isinstance(t, (int, float)) or t < 0 or (c.duration is not None and t > c.duration):
                raise CommandError("sim_time out of range")
            c.sim_time = float(t)
            self.schedule.clear()  # pending actions belong to the old timeline
            self._invalidate_candidates("timeline seek")
            self._update_states()
            self.generation += 1
            self.revision += 1
            self.log("SEEK", f"Seeked to T+{t:.0f}s; pending actions invalidated", command_id=cmd.command_id)
            return [("SIMULATION_RESET", self.snapshot())]
        elif cmd.type == "REQUEST_CAMERA":
            mode = p.get("mode")
            if mode not in CAMERA_MODES:
                raise CommandError(f"mode must be one of {sorted(CAMERA_MODES)}")
            self.camera_request = {"mode": mode, "command_id": cmd.command_id, "sim_time": c.sim_time}
            self.revision += 1
            self.log("CAMERA_REQUESTED", f"Operator requested simulator camera: {mode}", command_id=cmd.command_id)
            return [("CAMERA_REQUESTED", self.camera_request)]
        elif cmd.type in ("ASSESS_DECISION", "SIMULATE_CANDIDATE", "APPROVE_MANOEUVRE", "REJECT_MANOEUVRE"):
            return self._decision_command(cmd)
        elif cmd.type == "SELECT_CONJUNCTION":
            cid = p.get("conjunction_id")
            if not self.conjunction or cid != self.conjunction["conjunction_id"]:
                raise CommandError(f"unknown conjunction '{cid}'")
            self.selected_conjunction = cid
        elif cmd.type == "SELECT_OBJECT":
            oid = p.get("object_id")
            if oid not in self.objects:
                raise CommandError(f"unknown object '{oid}'")
            self.selected_object = oid
        self.revision += 1
        if cmd.type in ("PLAY", "PAUSE", "SET_TIME_SCALE"):
            self.log(cmd.type, f"{cmd.type.replace('_', ' ').title()} ({c.time_scale}x)", command_id=cmd.command_id)
            return [("CLOCK_UPDATE", {"clock": c.to_dict()})]
        return [("STATE_UPDATE", {**self.state_payload(), "selected_object": self.selected_object,
                                  "selected_conjunction": self.selected_conjunction})]

    # ---------------------------------------------------------------- live monitoring (God's Eye View integration)
    def live_snapshot(self) -> dict:
        m = self.live_monitor
        if m is None:
            return {"available": False}
        sel = m.entry(self.live_selected) if self.live_selected is not None else None
        out = {"available": True, **m.meta(), "selected": self.live_selected, "selected_entry": sel,
               "track": self.live_track, "track_provenance": "propagated_estimate (SGP4 forecast of one orbit)",
               **self.live_extra, "screening": self.live_screening, "inspect": self.live_inspect, "whatif": self.live_whatif}
        if self.operating_mode == "live_monitoring":
            out["entries"] = m.entries
        return out

    def live_catalogue_event(self) -> tuple[str, dict]:
        return ("LIVE_CATALOGUE", self.live_snapshot())

    def _live_command(self, cmd: Command) -> list[tuple[str, dict]]:
        p, m = cmd.payload, self.live_monitor
        if cmd.type == "SET_OPERATING_MODE":
            mode = p.get("mode")
            if mode not in OPERATING_MODES:
                raise CommandError(f"mode must be one of {list(OPERATING_MODES)}")
            if mode == "live_monitoring" and self.presentation.get("active"):
                raise CommandError("a presentation is running — exit it before switching to live monitoring")
            if mode == "live_monitoring" and (m is None or (not m.entries and not m.loading and m.loaded_at is not None)):
                raise CommandError("live catalogue not loaded yet (see provider status)")
            if mode == "live_monitoring":
                self.clock.running = False  # the simulation clock holds; live mode runs on the UTC clock
            self.operating_mode = mode
            self.revision += 1
            self.log("MODE_CHANGED", f"Operating mode: {mode.replace('_', ' ')}", command_id=cmd.command_id)
            return [("MODE_CHANGED", {"operating_mode": mode, "clock": self.clock.to_dict(), "live": self.live_snapshot()})]
        # LIVE_SELECT
        nid = p.get("norad_id")
        if nid is None:
            self.live_selected, self.live_track, self.live_extra, self.live_screening = None, [], {}, None
        else:
            if not isinstance(nid, int) or m is None or m.entry(nid) is None:
                raise CommandError(f"unknown catalogue object {nid!r}")
            from app.core.config import get_settings
            from app.live.proximity import ground_track, passes
            st = get_settings()
            self.live_selected, self.live_track = nid, m.track(nid)
            self.live_extra = {"ground_track": ground_track(m, nid),
                               "passes": {**passes(m, nid, st.orbis_ground_station_lat, st.orbis_ground_station_lon),
                                          "observer_name": st.orbis_ground_station_name}}
            if self.live_screening and self.live_screening.get("selected") != nid:
                self.live_screening = None
        self.revision += 1
        e = m.entry(nid) if nid is not None and m else None
        self.log("LIVE_SELECTED", f"Live selection: {e['name']} (NORAD {nid})" if e else "Live selection cleared", command_id=cmd.command_id)
        return [("LIVE_SELECTED", {"selected": self.live_selected, "selected_entry": e, "track": self.live_track, **self.live_extra,
                                   "screening": self.live_screening})]

    # ---------------------------------------------------------------- Phase 09: optimisation + counterfactual twin
    def screening_inputs(self, candidate_id: str | None):
        """Trajectory functions (read-only) for screening: original primary, and optionally a candidate's revised path."""
        from app.digital_twin.twin import rtn_to_eci
        prim, _ = self._primary_secondary()
        paths = {"original": prim.at}
        if candidate_id:
            c = self.candidates.get(candidate_id)
            if c is None or c["generation"] != self.generation:
                raise CommandError(f"unknown or stale candidate '{candidate_id}'")
            tb = c["manoeuvre_time_s"]
            rb, vb = prim.at(tb)
            v2 = add(vb, rtn_to_eci(rb, vb, tuple(x / 1000 for x in c["delta_v_rtn_m_s"])))
            paths[candidate_id] = lambda t, tb=tb, rb=rb, v2=v2: prim.at(t) if t < tb else propagate(rb, v2, t - tb)
        return paths

    def apply_screening(self, results: dict, objs: list, command_id: str | None = None) -> None:
        flagged_ids = {e["object_id"] for r in results.values() for e in r["events"]}
        self.screen_objects = [o for o in objs if o["id"] in flagged_ids]
        self.screening = {"generation": self.generation, "created_at": time.time(), "results": results,
                          "label": "SYNTHETIC multi-object population — preliminary screening, not a safety guarantee"}
        for key, r in results.items():
            if key in self.candidates:
                self.candidates[key]["secondary_screening"] = {"events": len(r["events"]),
                                                               "closest_km": min((e["miss_km"] for e in r["events"]), default=None)}
        self.revision += 1
        o = results.get("original", {"events": []})
        self.log("SCREENING_READY", f"Secondary screening: {len(o['events'])} approaches < {o.get('report_threshold_km', 25):g} km on the "
                 f"original trajectory" + "".join(f"; {k}: {len(v['events'])}" for k, v in results.items() if k != "original"),
                 command_id=command_id)

    def apply_optimization(self, report: dict, command_id: str | None = None) -> None:
        """Validate every optimiser proposal independently with the numerical twin; store as hypothetical candidates."""
        for pr in report["proposals"]:
            tb, dr, dt, dn = pr["x"]
            c = self._simulate(round(tb, 3), (round(dr, 5), round(dt, 5), round(dn, 5)), command_id=command_id, origin=f"optimizer:{pr['method']}")
            pr["candidate_id"], pr["validated_status"] = c["candidate_id"], c["status"]
            pr["numerical_miss_km"] = c["revised"]["miss_km"]
        report["generation"] = self.generation
        report["created_at"] = time.time()
        self.optimization = report
        self.revision += 1
        ok = sum(p["validated_status"] == "validated" for p in report["proposals"])
        self.log("OPTIMIZATION_READY", f"Optimisation: {len(report['proposals'])} proposals, {ok} validated by the numerical twin "
                 f"(min |dv| {min((p['dv_m_s'] for p in report['proposals']), default=float('nan')):.3f} m/s)", command_id=command_id)

    def _load_sandbox(self, cmd: Command, role: ClientRole) -> list[tuple[str, dict]]:
        """Judges' sandbox: copy a real satellite's current state into a practice scenario and place an object in its path."""
        if role not in ("ground_station", "simulator"):
            raise CommandError("LOAD_SANDBOX requires a simulator or ground-station client")
        if self.presentation.get("active"):
            raise CommandError("a presentation is running — exit it first")
        p, m = cmd.payload, self.live_monitor
        if p.get("partner_norad_id") is not None:
            self.sandbox = self._pair_sandbox(p, m)
            nid = p.get("norad_id")
        else:
            nid = self._placed_sandbox(p, m)
        if self.operating_mode != "simulation":
            self.operating_mode = "simulation"  # the sandbox runs on the simulation engine; live monitoring is untouched
            self.log("MODE_CHANGED", "Operating mode: simulation (sandbox)", command_id=cmd.command_id)
        self.load_scenario(SANDBOX_ID)
        self.generation += 1
        self.decisions[-1]["generation"] = self.generation
        self.revision += 1
        self.log("SCENARIO_CHANGED", f"Loaded {self.sandbox.name} (NORAD {nid}, practice copy)", command_id=cmd.command_id)
        self._log_conjunction()
        return [("SCENARIO_CHANGED", self.snapshot())]

    def _pair_sandbox(self, p: dict, m) -> Scenario:
        """Practice copy of a real close approach between two catalogued objects."""
        from datetime import datetime
        from app.live.proximity import state_at
        from app.simulation.scenarios import pair_scenario
        try:
            a, b = int(p.get("norad_id")), int(p.get("partner_norad_id"))
            tca = datetime.fromisoformat(str(p.get("tca_utc")))
            lead_s = float(p.get("lead_min", 90.0)) * 60.0
        except (TypeError, ValueError):
            raise CommandError("a practice plan needs norad_id, partner_norad_id and tca_utc") from None
        if not 10 * 60 <= lead_s <= 6 * 3600:
            raise CommandError("lead_min must be between 10 and 360")
        ea, eb = (m.entry(a), m.entry(b)) if m is not None else (None, None)
        sa, sb = (state_at(m, a, tca), state_at(m, b, tca)) if ea and eb else (None, None)
        if not sa or not sb:
            raise CommandError("both objects must be in the live catalogue with a valid orbit at that time")
        return pair_scenario(ea["name"], *sa, eb["name"], eb.get("class") == "debris", *sb, tca.isoformat(), lead_s)

    def _placed_sandbox(self, p: dict, m) -> int:
        """Copy of a real satellite with a user-placed object in its path."""
        try:
            nid = int(p.get("norad_id"))
            vals = {k: float(p.get(k)) for k in SANDBOX_LIMITS}
        except (TypeError, ValueError):
            raise CommandError("LOAD_SANDBOX needs norad_id, miss_km, crossing_deg and tca_min") from None
        for k, (lo, hi) in SANDBOX_LIMITS.items():
            if not lo <= vals[k] <= hi:
                raise CommandError(f"{k} must be between {lo:g} and {hi:g}")
        kind = p.get("kind", "debris")
        if kind not in ("debris", "satellite"):
            raise CommandError("kind must be 'debris' or 'satellite'")
        est = m.estimate(nid) if m is not None else None
        if est is None:
            raise CommandError(f"no current position for NORAD {nid} (live catalogue not loaded or object unknown)")
        self.sandbox = sandbox_scenario(est["name"], est["r_km"], est["v_km_s"], est["utc"], kind=kind, **vals)
        return nid

    def _branch_command(self, cmd: Command) -> list[tuple[str, dict]]:
        p = cmd.payload
        if cmd.type == "SELECT_BRANCH":
            bid = p.get("branch_id")
            cf = self.counterfactuals
            if bid is not None and (not cf or bid not in {b["branch_id"] for b in cf["branches"]}):
                raise CommandError(f"unknown branch '{bid}'")
            self.selected_branch = bid
            self.revision += 1
            return [("BRANCH_SELECTED", {"selected_branch": bid})]
        ref = self.candidates.get(p.get("candidate_id"))
        if ref is None:
            raise CommandError("BUILD_COUNTERFACTUALS needs a reference candidate_id")
        if ref["generation"] != self.generation:
            raise CommandError("reference candidate belongs to an older timeline")
        prim, sec = self._primary_secondary()
        tb, dv = ref["manoeuvre_time_s"], ref["delta_v_rtn_m_s"]
        tca = self.conjunction["tca_s"] if self.conjunction else self.scenario.duration_s
        delayed_t = round(min(tca - 120.0, tb + (tca - tb) / 2), 1)
        specs = [("delayed", f"same delta-v, burn delayed to T+{delayed_t:.0f}s", delayed_t, dv),
                 ("reduced", "same burn time, delta-v reduced by 50 %", tb, [x * 0.5 for x in dv])]
        branches = [{"branch_id": "BR-NONE", "kind": "no_manoeuvre", "label": "No manoeuvre (original trajectory)", "candidate_id": None,
                     "miss_km": self.conjunction["miss_km"] if self.conjunction else None,
                     "tca_s": self.conjunction["tca_s"] if self.conjunction else None, "delta_v_m_s": 0.0, "status": "reference",
                     "collision_probability": (self.conjunction or {}).get("collision_probability")},
                    {"branch_id": f"BR-{ref['candidate_id']}", "kind": "reference", "label": f"Reference {ref['candidate_id']} ({ref.get('origin', 'operator')})",
                     "candidate_id": ref["candidate_id"], "miss_km": ref["revised"]["miss_km"], "tca_s": ref["revised"]["tca_s"],
                     "delta_v_m_s": ref["delta_v_m_s"], "status": ref["status"], "collision_probability": ref["revised"]["collision_probability"]}]
        for kind, label, t, v in specs:
            c = self._simulate(t, v, command_id=cmd.command_id, origin=f"counterfactual:{kind}")
            branches.append({"branch_id": f"BR-{c['candidate_id']}", "kind": kind, "label": label, "candidate_id": c["candidate_id"],
                             "miss_km": c["revised"]["miss_km"], "tca_s": c["revised"]["tca_s"], "delta_v_m_s": c["delta_v_m_s"],
                             "status": c["status"], "collision_probability": c["revised"]["collision_probability"]})
        for kind in ("A", "B"):  # presentation candidates, when present in this generation
            cid = (self.presentation or {}).get(f"candidate_{kind.lower()}")
            c = self.candidates.get(cid or "")
            if c and c["generation"] == self.generation and c["candidate_id"] != ref["candidate_id"]:
                branches.append({"branch_id": f"BR-{cid}", "kind": f"candidate_{kind}", "label": f"Candidate {kind}", "candidate_id": cid,
                                 "miss_km": c["revised"]["miss_km"], "tca_s": c["revised"]["tca_s"], "delta_v_m_s": c["delta_v_m_s"],
                                 "status": c["status"], "collision_probability": c["revised"]["collision_probability"]})
        self.counterfactuals = {"set_id": f"CF-{uuid.uuid4().hex[:6].upper()}", "generation": self.generation,
                                "original_state_ref": {"object_id": prim.object_id, "fingerprint": fingerprint(prim), "revision": self.revision},
                                "assumptions": "Two-body force model for all branches (same as the authoritative state); each branch is an "
                                               "independent numerical propagation from the same immutable original state.",
                                "branches": branches, "created_at": time.time()}
        self.selected_branch = "BR-NONE"
        self.revision += 1
        self.log("COUNTERFACTUALS_READY", f"Counterfactual set {self.counterfactuals['set_id']}: {len(branches)} branches "
                 f"(reference {ref['candidate_id']})", command_id=cmd.command_id)
        return [("COUNTERFACTUALS_READY", self.decision_state())]

    # ---------------------------------------------------------------- Phase 06: decisions, twin, approvals
    def _primary_secondary(self):
        p = next((o for o in self.objects.values() if o.role == "primary"), None)
        s = next((o for o in self.objects.values() if o.role == "secondary"), None)
        return p, s

    def decision_state(self) -> dict:
        return {"decisions": self.decisions[-20:], "candidates": list(self.candidates.values()),
                "manoeuvres": self.manoeuvres[-20:], "dv_used_m_s": self.dv_used_m_s, "policy": POLICY.to_dict(),
                "optimization": self.optimization, "counterfactuals": self.counterfactuals, "selected_branch": self.selected_branch,
                "screening": self.screening}

    def _invalidate_candidates(self, why: str) -> None:
        for c in self.candidates.values():
            if c["status"] in ("validated", "approved"):
                c["status"] = "invalidated"
                c["status_detail"] = f"Invalidated: {why} (generation {self.generation})."

    def _decide(self, prediction: dict | None) -> dict:
        d = decide(self.conjunction, prediction, self.models_ready(), POLICY, self.clock.sim_time, self.generation,
                   self.scenario.scenario_id if self.scenario else None)
        self.decisions.append(d)
        del self.decisions[:-50]
        return d

    def _simulate(self, burn: float, dv, command_id: str | None = None, origin: str = "operator") -> dict:
        """Digital-twin candidate on the CURRENT state (the active orbital state is only read)."""
        prim, sec = self._primary_secondary()
        if prim is None or sec is None or self.conjunction is None:
            raise CommandError("scenario has no primary/secondary conjunction")
        orig = find_tca(prim.at, sec.at, self.clock.sim_time, self.scenario.duration_s)
        orig["collision_probability"] = self.conjunction.get("collision_probability")
        cand = simulate_candidate(prim, sec, self.clock.sim_time, self.scenario.duration_s, burn, dv, orig,
                                  self.scenario.covariance, self.dv_used_m_s, self.revision, self.generation)
        cand["origin"] = origin
        self.candidates[cand["candidate_id"]] = cand
        while len(self.candidates) > MAX_CANDIDATES:
            self.candidates.popitem(last=False)
        self.revision += 1  # candidate list changed; the ACTIVE orbital state is untouched
        failed = [c["constraint"] for c in cand["constraints"] if not c["passed"]]
        self.log("CANDIDATE_VALIDATED", f"{cand['candidate_id']}: |dv| {cand['delta_v_m_s']:.3f} m/s at T+{burn:.0f}s -> miss "
                 f"{orig['miss_km']:.3f} -> {cand['revised']['miss_km']:.3f} km; "
                 + ("VALIDATED" if not failed else "REJECTED (" + ", ".join(failed) + ")"),
                 command_id=command_id, candidate_id=cand["candidate_id"])
        return cand

    def _decision_command(self, cmd: Command) -> list[tuple[str, dict]]:
        p = cmd.payload
        if self.scenario is None:
            raise CommandError("no scenario loaded")
        if cmd.type == "ASSESS_DECISION":
            pid = p.get("prediction_id")
            pred = None
            if pid:
                pred = next((x for x in self.predictions if x["prediction_id"] == pid), None)
                if pred is None:
                    raise CommandError(f"unknown prediction '{pid}'")
            d = self._decide(pred)
            self.revision += 1
            self.log("DECISION_UPDATED", f"Decision {d['outcome'].replace('_', ' ')}"
                     + (f" (illustrative link: CDM event {pred['event_id']})" if pred else " (physical screening only)"),
                     command_id=cmd.command_id, decision_id=d["decision_id"])
            return [("DECISION_UPDATED", self.decision_state())]

        if cmd.type == "SIMULATE_CANDIDATE":
            prim, sec = self._primary_secondary()
            if prim is None or sec is None or self.conjunction is None:
                raise CommandError("scenario has no primary/secondary conjunction")
            try:
                burn = float(p["manoeuvre_time_s"])
                dv = [float(x) for x in p["delta_v_rtn_m_s"]]
            except (KeyError, TypeError, ValueError):
                raise CommandError("payload needs manoeuvre_time_s and delta_v_rtn_m_s [R, T, N] in m/s")
            if len(dv) != 3 or not all(math.isfinite(x) for x in [burn, *dv]):
                raise CommandError("delta_v_rtn_m_s must be three finite numbers")
            if sum(x * x for x in dv) > 100.0 ** 2:
                raise CommandError("delta-v magnitude above 100 m/s is outside the simulator's scope")
            self._simulate(burn, dv, command_id=cmd.command_id)
            return [("CANDIDATE_VALIDATED", self.decision_state())]

        cid = p.get("candidate_id")
        cand = self.candidates.get(cid)
        if cand is None:
            raise CommandError(f"unknown candidate '{cid}'")
        if cmd.type == "REJECT_MANOEUVRE":
            if cand["status"] not in ("validated", "rejected_by_validation"):
                raise CommandError(f"candidate is {cand['status']}; cannot reject")
            cand["status"], cand["status_detail"] = "rejected_by_operator", "Rejected by the ground-station operator."
            self.revision += 1
            self.log("MANOEUVRE_REJECTED", f"{cid} rejected by operator", command_id=cmd.command_id, candidate_id=cid)
            return [("MANOEUVRE_REJECTED", self.decision_state())]

        # APPROVE_MANOEUVRE — every check from master prompt 11.7
        token = get_settings().orbis_operator_token
        pres = self.presentation
        # In a presentation the operator authenticated with the token at START; the judge's press is the approval
        # for exactly the presented candidate of exactly this run, in the AWAITING_APPROVAL stage.
        judge = (pres.get("active") and pres["state"] == "AWAITING_APPROVAL" and cid == pres.get("candidate_b")
                 and p.get("presentation_run_id") == pres.get("run_id"))
        if not judge and not hmac.compare_digest(str(p.get("operator_token", "")), token):
            raise CommandError("operator authorisation failed (invalid operator token)")
        if cmd.generation is None or cmd.generation != self.generation or cand["generation"] != self.generation:
            raise CommandError(f"stale scenario generation (candidate {cand['generation']}, current {self.generation})")
        if cand["status"] in ("approved", "executed"):
            raise CommandError(f"candidate already {cand['status']} (duplicate approval refused)")
        if cand["status"] != "validated":
            raise CommandError(f"candidate status is {cand['status']}; only validated candidates can be approved")
        prim, _ = self._primary_secondary()
        if prim is None or fingerprint(prim) != cand["initial_state_ref"]["fingerprint"]:
            raise CommandError("state incompatible: the primary's authoritative state changed since this candidate was simulated")
        if cand["manoeuvre_time_s"] <= self.clock.sim_time + 1.0:
            raise CommandError("scheduled manoeuvre time has passed (or is < 1 s away)")
        if any(c["status"] == "approved" for c in self.candidates.values()):
            raise CommandError("another approved manoeuvre is already pending")
        cand["status"], cand["status_detail"] = "approved", f"Approved by ground-station operator (command {cmd.command_id})."
        cand["approved_at"] = time.time()
        self.schedule.append(ScheduledAction(cand["manoeuvre_time_s"], cid, lambda s, c=cid: s._execute(c)))
        self.schedule.sort()
        self.revision += 1
        self.log("MANOEUVRE_AUTHORISED", f"{cid} approved — simulated burn scheduled at T+{cand['manoeuvre_time_s']:.0f}s "
                 "(no real spacecraft command)", command_id=cmd.command_id, candidate_id=cid)
        return [("MANOEUVRE_AUTHORISED", self.decision_state()), *director.on_approved(self, cid)]

    def _execute(self, cid: str) -> dict:
        """Scheduled action: apply the approved delta-v to the AUTHORITATIVE state at exactly its sim time."""
        cand = self.candidates.get(cid)
        prim, _ = self._primary_secondary()
        if cand is None or cand["status"] != "approved" or prim is None:
            return self.log("MANOEUVRE_ABORTED", f"{cid}: not executed (no longer approved)", candidate_id=cid)
        if fingerprint(prim) != cand["initial_state_ref"]["fingerprint"]:
            cand["status"], cand["status_detail"] = "aborted", "State changed after approval; execution aborted."
            return self.log("MANOEUVRE_ABORTED", f"{cid}: state changed after approval; aborted", candidate_id=cid)
        t = self.clock.sim_time
        r, v = prim.at(t)
        dv = rtn_to_eci(r, v, tuple(c / 1000.0 for c in cand["delta_v_rtn_m_s"]))
        prim.ref_time, prim.r_ref, prim.v_ref = t, r, tuple(a + b for a, b in zip(v, dv))
        self.dv_used_m_s += cand["delta_v_m_s"]
        self._recompute_trajectories()
        self._update_states()
        before = cand["original"]
        self.assess_conjunction()
        cand["status"], cand["status_detail"] = "executed", f"Simulated burn applied at T+{t:.1f}s."
        rec = {"candidate_id": cid, "executed_sim_time_s": t, "executed_at": time.time(), "delta_v_m_s": cand["delta_v_m_s"],
               "delta_v_rtn_m_s": cand["delta_v_rtn_m_s"], "delta_v_eci_m_s": [round(c * 1000, 6) for c in dv], "miss_before_km": before["miss_km"],
               "miss_after_km": self.conjunction["miss_km"], "predicted_miss_km": cand["revised"]["miss_km"],
               "tca_after_s": self.conjunction["tca_s"], "collision_probability_after": self.conjunction.get("collision_probability"),
               "generation": self.generation, "note": "Simulated execution only — no command sent to any spacecraft."}
        self.manoeuvres.append(rec)
        for other in self.candidates.values():  # every other pending candidate referred to the old state
            if other["status"] == "validated":
                other["status"], other["status_detail"] = "invalidated", "Invalidated: primary state changed by an executed manoeuvre."
        self._decide(None)
        return self.log("MANOEUVRE_EXECUTED", f"{cid} executed (simulated): |dv| {cand['delta_v_m_s']:.3f} m/s; miss "
                        f"{before['miss_km']:.3f} -> {self.conjunction['miss_km']:.3f} km (twin predicted "
                        f"{cand['revised']['miss_km']:.3f} km)", candidate_id=cid)


class SessionManager:
    def __init__(self, default_session_id: str) -> None:
        self.default_session_id = default_session_id
        s = MissionSession(default_session_id)
        if DEFAULT_SCENARIO in SCENARIOS:  # test fixtures only: the app starts with no practice scenario loaded
            s.load_scenario(DEFAULT_SCENARIO)
            s.log("SCENARIO_CHANGED", f"Loaded {s.scenario.name}")
            s._log_conjunction()
        self._sessions: dict[str, MissionSession] = {default_session_id: s}

    def get(self, session_id: str) -> MissionSession | None:
        return self._sessions.get(session_id)

    @property
    def default(self) -> MissionSession:
        return self._sessions[self.default_session_id]

    def all(self):
        return self._sessions.values()

    def add_client(self, session: MissionSession, role: ClientRole) -> ClientInfo:
        info = ClientInfo(uuid.uuid4().hex[:12], role, time.time())
        session.clients[info.client_id] = info
        return info

    def remove_client(self, session: MissionSession, client_id: str) -> None:
        session.clients.pop(client_id, None)
