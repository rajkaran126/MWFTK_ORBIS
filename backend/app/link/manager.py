"""Mission Link (Phase 10 / 10P): pairing, exclusive roles, heartbeat, revision acknowledgement,
real network performance metrics, connection history, readiness checks and connection status.

* The Ground Station claims its role with the server-side operator token (a human-held secret) and receives a device
  token (UUID). It can then issue a six-digit pairing code (also offered as a QR link) valid for 5 minutes, single use.
* Pairing codes are stored only as a SHA-256 verifier (never plaintext) and voided after MAX_CODE_ATTEMPTS wrong guesses.
* The Simulator redeems the code and receives its own device token. Device tokens are bound to one role.
* Each role is exclusive: one device holds it. The same device may reconnect (snapshot recovery replaces its old
  connection); a different device is refused (4409) until the holder is released or unpaired.
* Clients send HEARTBEAT every 2 s; a peer silent >= DEGRADED_S (4 s) is flagged DEGRADED; silent > TIMEOUT_S (6 s)
  is declared lost and disconnected.
* Clients acknowledge the session revision they have applied (ACK). "Synchronised" requires both laptops online and
  both acknowledgements at the current revision (or within the configured tolerance).

Active presence lives in runtime memory; pairings are kept as fingerprints in the pairing file
(ORBIS_LINK_STORE). The database schema is main's supabase/migrations (no separate Mission Link tables).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import math
import secrets
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone

PAIR_CODE_TTL_S = 300.0  # 5 minutes (configurable)
MAX_CODE_ATTEMPTS = 5  # wrong guesses before the current code is voided (6-digit code brute-force guard)
HEARTBEAT_S = 2.0
DEGRADED_S = 4.0
TIMEOUT_S = 6.0
SYNC_LAG_TOLERANCE = 0
MAX_EVENTS = 200
MAX_RTT_SAMPLES = 60
LINK_ROLES = ("simulator", "ground_station")


def _hash_code(code: str, salt: str) -> str:
    return hashlib.sha256(f"{salt}:{code}".encode("utf-8")).hexdigest()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _percentile(samples: list[float], pct: float) -> float | None:
    if not samples:
        return None
    s = sorted(samples)
    k = max(0, min(len(s) - 1, math.ceil(pct * len(s)) - 1))
    return round(s[k], 2)


def classify_network_quality(
    online: bool,
    heartbeat_age_s: float | None,
    rtt_ms: float | None,
    revision_lag: int | None,
) -> str:
    if not online:
        return "DISCONNECTED"
    if (revision_lag is not None and revision_lag > 5) or (rtt_ms is not None and rtt_ms >= 400.0):
        return "UNSTABLE"
    if (heartbeat_age_s is not None and heartbeat_age_s >= DEGRADED_S) or (rtt_ms is not None and rtt_ms >= 150.0):
        return "DEGRADED"
    if rtt_ms is not None and rtt_ms < 50.0 and (revision_lag is None or revision_lag == 0):
        return "EXCELLENT"
    return "GOOD"


class LinkError(Exception):
    def __init__(self, reason: str, code: int = 4401):
        super().__init__(reason)
        self.reason, self.code = reason, code


@dataclass
class Device:
    token: str
    role: str
    paired_at: float
    device_name: str = ""
    role_ownership_status: str = "active"
    revoked_at: float | None = None


@dataclass
class _PairingCodeRecord:
    pairing_id: str
    salt: str
    verifier: str
    created_at: float
    expires_mono: float
    expires_at_utc: str
    bad_attempts: int = 0


@dataclass
class Peer:
    client_id: str
    role: str
    device: str | None
    last_seen: float = field(default_factory=time.monotonic)
    acked_revision: int = -1
    applied_revision: int = -1
    generation: int | None = None
    rtt_ms: float | None = None
    rtt_samples: deque[float] = field(default_factory=lambda: deque(maxlen=MAX_RTT_SAMPLES))
    clock_offset_ms: float | None = None
    messages_received: int = 0
    reconnect_count: int = 0
    snapshot_recovery_ms: float | None = None
    connected_at: float = field(default_factory=time.time)
    degraded_logged: bool = False


def _key(token: str | None) -> str:
    """Devices are stored by a SHA-256 fingerprint of their token; the token itself is never kept on disk."""
    return hashlib.sha256((token or "").encode()).hexdigest()


class MissionLink:
    def __init__(
        self,
        operator_token: str,
        required: bool = True,
        store=None,
        *,
        pair_code_ttl_s: float = PAIR_CODE_TTL_S,
        heartbeat_s: float = HEARTBEAT_S,
        degraded_s: float = DEGRADED_S,
        timeout_s: float = TIMEOUT_S,
        sync_lag_tolerance: int = SYNC_LAG_TOLERANCE,
    ) -> None:
        self._operator_token = operator_token
        self.required = required
        self.pair_code_ttl_s = pair_code_ttl_s
        self.heartbeat_s = heartbeat_s
        self.degraded_s = degraded_s
        self.timeout_s = timeout_s
        self.sync_lag_tolerance = sync_lag_tolerance
        self._store = store  # optional Path: pairings survive server restarts (no re-pairing after a restart)
        self.devices: dict[str, Device] = {}  # fingerprint -> device (Device.token holds the fingerprint)
        self.holder: dict[str, str] = {}  # role -> device fingerprint
        if store is not None and store.exists():
            try:
                for d in json.loads(store.read_text(encoding="utf-8")):
                    self.devices[d["token"]] = Device(d["token"], d["role"], d["paired_at"], device_name=d.get("device_name", ""))
            except (ValueError, KeyError, TypeError):
                self.devices = {}  # unreadable file: pair again
        self._code_rec: _PairingCodeRecord | None = None
        self.peers: dict[str, Peer] = {}  # client_id -> peer
        self.events: deque[dict] = deque(maxlen=MAX_EVENTS)
        self._reconnects_by_device: dict[str, int] = {}

    def _record_event(self, event_type: str, role: str | None = None, device_id: str | None = None, **meta) -> None:
        self.events.append({
            "event_id": str(uuid.uuid4()),
            "event_type": event_type,
            "event_timestamp": _utc_now(),
            "role": role,
            "device_id": device_id[:8] if device_id else None,  # never log full bearer token
            "metadata": meta,
        })

    # ------------------------------------------------------------------ pairing
    def claim_ground_station(self, operator_token: str, device_name: str = "Ground Station") -> Device:
        if not hmac.compare_digest(str(operator_token), self._operator_token):
            self._record_event("CLAIM_REJECTED", role="ground_station", reason="invalid_operator_token")
            raise LinkError("invalid operator token", 4403)
        dev = self._issue("ground_station", device_name=device_name)
        self._record_event("DEVICE_PAIRED", role="ground_station", device_id=dev.token, device_name=dev.device_name)
        return dev

    def new_code(self, device_token: str) -> dict:
        dev = self.device(device_token)
        if dev is None or dev.role != "ground_station":
            raise LinkError("only the paired Ground Station can issue a pairing code", 4403)
        code = f"{secrets.randbelow(1_000_000):06d}"
        salt = secrets.token_hex(16)
        now_t = time.time()
        expires_utc = datetime.fromtimestamp(now_t + self.pair_code_ttl_s, tz=timezone.utc).isoformat()
        self._code_rec = _PairingCodeRecord(
            pairing_id=str(uuid.uuid4()),
            salt=salt,
            verifier=_hash_code(code, salt),
            created_at=now_t,
            expires_mono=time.monotonic() + self.pair_code_ttl_s,
            expires_at_utc=expires_utc,
        )
        self._record_event(
            "CODE_ISSUED",
            role="ground_station",
            device_id=dev.token,
            pairing_id=self._code_rec.pairing_id,
            expires_in_s=self.pair_code_ttl_s,
        )
        return {
            "code": code,
            "pairing_id": self._code_rec.pairing_id,
            "expires_in_s": self.pair_code_ttl_s,
            "expires_at": expires_utc,
        }

    def redeem(self, code: str, device_name: str = "Space Simulator") -> Device:
        rec = self._code_rec
        if rec is None:
            raise LinkError("invalid or expired pairing code", 4403)
        if time.monotonic() > rec.expires_mono:
            self._code_rec = None
            self._record_event("CODE_EXPIRED", role="simulator", pairing_id=rec.pairing_id)
            raise LinkError("invalid or expired pairing code", 4403)
        candidate = _hash_code(str(code).strip(), rec.salt)
        if not hmac.compare_digest(candidate, rec.verifier):
            rec.bad_attempts += 1
            if rec.bad_attempts >= MAX_CODE_ATTEMPTS:
                self._code_rec = None  # void it: the Ground Station must issue a new code
                self._record_event("CODE_VOIDED", role="simulator", pairing_id=rec.pairing_id, attempts=rec.bad_attempts)
                raise LinkError("too many wrong attempts: ask the Ground Station for a new code", 4403)
            self._record_event("CODE_REJECTED", role="simulator", pairing_id=rec.pairing_id, attempts=rec.bad_attempts)
            raise LinkError("invalid or expired pairing code", 4403)
        pairing_id = rec.pairing_id
        self._code_rec = None  # single use
        dev = self._issue("simulator", device_name=device_name)
        self._record_event("CODE_REDEEMED", role="simulator", device_id=dev.token, pairing_id=pairing_id)
        return dev

    def _issue(self, role: str, device_name: str = "") -> Device:
        # pairing a new device for a role replaces (unpairs) the previous one
        replaced_prev = False
        for tok, d in list(self.devices.items()):
            if d.role == role:
                d.role_ownership_status = "revoked"
                d.revoked_at = time.time()
                del self.devices[tok]
                self._reconnects_by_device.pop(tok, None)
                replaced_prev = True
        self.holder.pop(role, None)
        dev = Device(str(uuid.uuid4()), role, time.time(), device_name=device_name or role.replace("_", " ").title())
        self.devices[_key(dev.token)] = Device(_key(dev.token), role, dev.paired_at, device_name=dev.device_name)
        if replaced_prev:
            self._record_event("ROLE_REPLACED", role=role, device_id=dev.token)
        self._save()
        return dev  # the real token goes to the device once; only its fingerprint is kept

    def device(self, token: str | None) -> Device | None:
        return self.devices.get(_key(token))

    def _save(self) -> None:
        if self._store is not None:
            self._store.parent.mkdir(parents=True, exist_ok=True)
            self._store.write_text(json.dumps([{"token": d.token, "role": d.role, "paired_at": d.paired_at, "device_name": d.device_name}
                                               for d in self.devices.values()]), encoding="utf-8")

    def unpair(self, role: str) -> None:
        for tok, d in list(self.devices.items()):
            if d.role == role:
                d.role_ownership_status = "revoked"
                d.revoked_at = time.time()
                del self.devices[tok]
                self._reconnects_by_device.pop(tok, None)
        self.holder.pop(role, None)
        self._record_event("DEVICE_UNPAIRED", role=role)
        self._save()

    # ------------------------------------------------------------------ connections
    def admit(self, client_id: str, role: str, device_token: str | None) -> str | None:
        """Admit a connection. Returns the client_id of an older connection of the same device to replace, if any."""
        if role not in LINK_ROLES or not self.required:
            self.peers[client_id] = Peer(client_id, role, device_token if role in LINK_ROLES else None)
            if role in LINK_ROLES:
                self._record_event("DEVICE_CONNECTED", role=role, device_id=device_token, client_id=client_id)
            return None
        dev = self.device(device_token)
        if dev is None or dev.role != role:
            raise LinkError(f"{role.replace('_', ' ')} is not paired", 4401)
        replaced = next((p.client_id for p in self.peers.values() if p.role == role), None)
        held = self.holder.get(role)
        if replaced and held and held != dev.token:
            raise LinkError(f"{role.replace('_', ' ')} role is held by another device", 4409)
        if replaced:
            self._reconnects_by_device[dev.token] = self._reconnects_by_device.get(dev.token, 0) + 1
        self.holder[role] = dev.token
        peer = Peer(
            client_id,
            role,
            dev.token,
            reconnect_count=self._reconnects_by_device.get(dev.token, 0),
        )
        self.peers[client_id] = peer
        self._record_event(
            "DEVICE_RECONNECTED" if replaced else "DEVICE_CONNECTED",
            role=role,
            device_id=dev.token,
            client_id=client_id,
            replaced=replaced,
        )
        return replaced

    def leave(self, client_id: str, reason: str = "disconnect") -> None:
        p = self.peers.pop(client_id, None)
        if p and p.role in LINK_ROLES:
            if not any(q.role == p.role for q in self.peers.values()):
                self.holder.pop(p.role, None)  # the device keeps its pairing and may reconnect
            self._record_event(
                "DEVICE_TIMEOUT" if reason == "timeout" else "DEVICE_DISCONNECTED",
                role=p.role,
                device_id=p.device,
                client_id=client_id,
            )

    def heartbeat(
        self,
        client_id: str,
        *,
        rtt_ms: float | None = None,
        clock_offset_ms: float | None = None,
        applied_revision: int | None = None,
        generation: int | None = None,
    ) -> None:
        p = self.peers.get(client_id)
        if p is None:
            return
        p.last_seen = time.monotonic()
        p.messages_received += 1
        p.degraded_logged = False
        if isinstance(rtt_ms, (int, float)) and 0.0 <= rtt_ms < 60_000.0:
            p.rtt_ms = round(float(rtt_ms), 2)
            p.rtt_samples.append(p.rtt_ms)
        if isinstance(clock_offset_ms, (int, float)) and abs(clock_offset_ms) < 86_400_000.0:
            p.clock_offset_ms = round(float(clock_offset_ms), 2)
        if isinstance(applied_revision, int) and applied_revision > p.applied_revision:
            p.applied_revision = applied_revision
        if isinstance(generation, int):
            p.generation = generation

    def ack(self, client_id: str, revision: int, generation: int | None = None) -> bool:
        p = self.peers.get(client_id)
        if p is None:
            return False
        if generation is not None:
            p.generation = generation
        if revision <= p.acked_revision:
            return False
        p.acked_revision = revision
        p.applied_revision = max(p.applied_revision, revision)
        return True

    def degraded(self) -> list[str]:
        now = time.monotonic()
        out = []
        for p in self.peers.values():
            age = now - p.last_seen
            if self.degraded_s <= age <= self.timeout_s:
                out.append(p.client_id)
                if not p.degraded_logged and p.role in LINK_ROLES:
                    p.degraded_logged = True
                    self._record_event("HEARTBEAT_DEGRADED", role=p.role, device_id=p.device, age_s=round(age, 2))
        return out

    def timed_out(self) -> list[str]:
        now = time.monotonic()
        return [p.client_id for p in self.peers.values() if now - p.last_seen > self.timeout_s]

    # ------------------------------------------------------------------ status & telemetry
    def status(self, revision: int, generation: int | None = None) -> dict:
        now = time.monotonic()
        roles = {}
        any_degraded = False
        connected_count = 0
        for role in LINK_ROLES:
            p = next((q for q in self.peers.values() if q.role == role), None)
            dev = next((d for d in self.devices.values() if d.role == role), None)
            online = p is not None
            if online:
                connected_count += 1
            age_s = round(now - p.last_seen, 2) if p else None
            rev_lag = max(0, revision - p.acked_revision) if (p and p.acked_revision >= 0) else (revision if p else None)
            if online and age_s is not None and age_s >= self.degraded_s:
                conn_state = "DEGRADED"
                any_degraded = True
            elif online:
                conn_state = "ONLINE"
            else:
                conn_state = "OFFLINE"
            if online:
                gen_mismatch = generation is not None and p.generation is not None and p.generation != generation
                if gen_mismatch or (rev_lag is not None and rev_lag > max(3, self.sync_lag_tolerance)):
                    sync_state = "DESYNCHRONIZED"
                elif p.acked_revision >= revision - self.sync_lag_tolerance:
                    sync_state = "SYNCHRONIZED"
                else:
                    sync_state = "SYNCHRONIZING"
            else:
                sync_state = "OFFLINE"
            quality = classify_network_quality(online, age_s, p.rtt_ms if p else None, rev_lag)
            roles[role] = {
                "online": online,
                "paired": dev is not None,
                "device_name": dev.device_name if dev else None,
                "connection_state": conn_state,
                "sync_state": sync_state,
                "acked_revision": p.acked_revision if p else None,
                "applied_revision": p.applied_revision if p else None,
                "revision_lag": rev_lag,
                "last_seen_s": round(now - p.last_seen, 1) if p else None,
                "rtt_ms": p.rtt_ms if p else None,
                "rtt_p50_ms": _percentile(list(p.rtt_samples), 0.50) if p else None,
                "rtt_p95_ms": _percentile(list(p.rtt_samples), 0.95) if p else None,
                "clock_offset_ms": p.clock_offset_ms if p else None,
                "clock_offset_note": "NTP-inspired estimate affected by network asymmetry" if (p and p.clock_offset_ms is not None) else None,
                "reconnect_count": p.reconnect_count if p else 0,
                "network_quality": quality,
                "messages_received": p.messages_received if p else 0,
            }
        sim, gs = roles["simulator"]["online"], roles["ground_station"]["online"]
        if sim and gs:
            synced = all(
                roles[r]["acked_revision"] is not None
                and roles[r]["acked_revision"] >= revision - self.sync_lag_tolerance
                for r in LINK_ROLES
            )
            state = "synchronised" if synced else "synchronising"
            if any_degraded:
                mission_state = "DEGRADED CONNECTION"
            elif synced:
                mission_state = "FULLY SYNCHRONIZED"
            else:
                mission_state = "SYNCHRONIZATION IN PROGRESS"
        elif sim:
            state = "awaiting_ground_station"
            mission_state = "AWAITING GROUND STATION"
        elif gs:
            state = "awaiting_simulator"
            mission_state = "AWAITING SPACE SIMULATOR"
        else:
            state = "no_devices"
            mission_state = "NO DEVICES CONNECTED"
        code_active = self._code_rec is not None and now < self._code_rec.expires_mono
        return {
            "state": state,
            "mission_state": mission_state,
            "connected_count": connected_count,
            "expected_count": 2,
            "all_systems_go": sim and gs and state == "synchronised" and not any_degraded,
            "revision": revision,
            "generation": generation,
            "roles": roles,
            "required": self.required,
            "pairing_code_active": code_active,
            "pairing_code_ttl_s": self.pair_code_ttl_s,
            "heartbeat_s": self.heartbeat_s,
            "degraded_s": self.degraded_s,
            "timeout_s": self.timeout_s,
            "server_time": _utc_now(),
        }

    def network_report(self, revision: int, generation: int | None = None) -> dict:
        st = self.status(revision, generation=generation)
        return {
            "mission_state": st["mission_state"],
            "connected_count": st["connected_count"],
            "revision": revision,
            "generation": generation,
            "heartbeat_s": self.heartbeat_s,
            "degraded_s": self.degraded_s,
            "timeout_s": self.timeout_s,
            "roles": st["roles"],
            "server_time": st["server_time"],
        }

    def history(self, limit: int = 50) -> list[dict]:
        lim = max(1, min(MAX_EVENTS, limit))
        return list(self.events)[-lim:][::-1]

    def readiness(self, session, *, monitor=None, predictions=None, db_status: str | None = None, gemini_available: bool | None = None) -> dict:
        st = self.status(session.revision, generation=session.generation)
        sim_r, gs_r = st["roles"]["simulator"], st["roles"]["ground_station"]
        items = [
            {"id": "simulator_connected", "label": "Space Simulator connected", "required": True,
             "status": "READY" if sim_r["online"] else "NOT READY",
             "detail": sim_r["connection_state"]},
            {"id": "ground_station_connected", "label": "Ground Station connected", "required": True,
             "status": "READY" if gs_r["online"] else "NOT READY",
             "detail": gs_r["connection_state"]},
            {"id": "dual_role_paired", "label": "Both roles paired to same mission", "required": True,
             "status": "READY" if (not self.required or (sim_r["paired"] and gs_r["paired"])) else "NOT READY",
             "detail": f"pairing required={self.required}"},
            {"id": "synchronization", "label": "Both clients synchronized", "required": True,
             "status": "READY" if st["state"] == "synchronised" else "NOT READY",
             "detail": st["mission_state"]},
            {"id": "backend_operational", "label": "Authoritative backend operational", "required": True,
             "status": "READY", "detail": f"session={session.session_id} rev={session.revision}"},
            {"id": "scenario_initialized", "label": "Mission scenario initialized", "required": True,
             "status": "READY" if session.scenario is not None else "NOT READY",
             "detail": session.scenario.scenario_id if session.scenario else "none"},
            {"id": "database", "label": "Supabase / PostgreSQL", "required": False,
             "status": "READY" if db_status == "ok" else "OPTIONAL",
             "detail": db_status or "not_configured"},
            {"id": "orbital_catalogue", "label": "Live orbital catalogue (CelesTrak)", "required": False,
             "status": "READY" if (monitor is not None and bool(getattr(monitor, "entries", None))) else "UNAVAILABLE",
             "detail": f"{len(getattr(monitor, 'entries', []))} objects" if monitor is not None else "not loaded"},
            {"id": "prediction_models", "label": "Scientific prediction models", "required": False,
             "status": "READY" if (predictions is not None and getattr(predictions, "status", None) == "ok") else "OPTIONAL",
             "detail": getattr(predictions, "status", "unavailable") if predictions is not None else "unavailable"},
            {"id": "gemini_assistant", "label": "LLUVIA / Gemini API", "required": False,
             "status": "READY" if gemini_available else "OPTIONAL",
             "detail": "configured" if gemini_available else "ORBIS_GEMINI_API_KEY not set"},
        ]
        mandatory_ready = all(i["status"] == "READY" for i in items if i["required"])
        return {
            "ready": mandatory_ready,
            "mission_state": "PRESENTATION READY" if mandatory_ready else st["mission_state"],
            "connected_count": st["connected_count"],
            "items": items,
            "server_time": st["server_time"],
        }
