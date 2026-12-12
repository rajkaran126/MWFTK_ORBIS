"""Mission Link (Phase 10, step 2): pairing, exclusive roles, heartbeat, revision acknowledgement and connection status.

* The Ground Station claims its role with the server-side operator token (a human-held secret) and receives a device
  token (UUID). It can then issue a six-digit pairing code (also offered as a QR link) valid for 10 minutes, single use.
* The Simulator redeems the code and receives its own device token. Device tokens are bound to one role.
* Each role is exclusive: one device holds it. The same device may reconnect (snapshot recovery replaces its old
  connection); a different device is refused until the holder is released or unpaired.
* Clients send HEARTBEAT every 2 s; a client silent for 6 s is declared lost and disconnected.
* Clients acknowledge the session revision they have applied (ACK). "Synchronised" requires both laptops online and
  both acknowledgements at the current revision.

Nothing here is persisted: restarting the server requires pairing again (deliberate for a demo deployment).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
import uuid
from dataclasses import dataclass, field

PAIR_CODE_TTL_S = 600.0
MAX_CODE_ATTEMPTS = 5  # wrong guesses before the current code is voided (a 6-digit code must not be brute-forced)
HEARTBEAT_S = 2.0
TIMEOUT_S = 6.0
LINK_ROLES = ("simulator", "ground_station")


class LinkError(Exception):
    def __init__(self, reason: str, code: int = 4401):
        super().__init__(reason)
        self.reason, self.code = reason, code


@dataclass
class Device:
    token: str
    role: str
    paired_at: float


@dataclass
class Peer:
    client_id: str
    role: str
    device: str | None
    last_seen: float = field(default_factory=time.monotonic)
    acked_revision: int = -1


def _key(token: str | None) -> str:
    """Devices are stored by a SHA-256 fingerprint of their token; the token itself is never kept on disk."""
    return hashlib.sha256((token or "").encode()).hexdigest()


class MissionLink:
    def __init__(self, operator_token: str, required: bool = True, store=None) -> None:
        self._operator_token = operator_token
        self.required = required
        self._store = store  # optional Path: pairings survive server restarts (no re-pairing after a restart)
        self.devices: dict[str, Device] = {}  # fingerprint -> device (Device.token holds the fingerprint)
        self.holder: dict[str, str] = {}  # role -> device fingerprint
        if store is not None and store.exists():
            try:
                for d in json.loads(store.read_text(encoding="utf-8")):
                    self.devices[d["token"]] = Device(d["token"], d["role"], d["paired_at"])
            except (ValueError, KeyError, TypeError):
                self.devices = {}  # unreadable file: pair again
        self._code: tuple[str, float] | None = None  # (code, expires monotonic)
        self._bad_attempts = 0
        self.peers: dict[str, Peer] = {}  # client_id -> peer

    # ------------------------------------------------------------------ pairing
    def claim_ground_station(self, operator_token: str) -> Device:
        if not hmac.compare_digest(str(operator_token), self._operator_token):
            raise LinkError("invalid operator token", 4403)
        return self._issue("ground_station")

    def new_code(self, device_token: str) -> dict:
        dev = self.device(device_token)
        if dev is None or dev.role != "ground_station":
            raise LinkError("only the paired Ground Station can issue a pairing code", 4403)
        code = f"{secrets.randbelow(1_000_000):06d}"
        self._code = (code, time.monotonic() + PAIR_CODE_TTL_S)
        self._bad_attempts = 0
        return {"code": code, "expires_in_s": PAIR_CODE_TTL_S}

    def redeem(self, code: str) -> Device:
        cur = self._code
        if cur is None or time.monotonic() > cur[1] or not hmac.compare_digest(str(code).strip(), cur[0]):
            if cur is not None:
                self._bad_attempts += 1
                if self._bad_attempts >= MAX_CODE_ATTEMPTS:
                    self._code = None  # void it: the Ground Station must issue a new code
                    raise LinkError("too many wrong attempts: ask the Ground Station for a new code", 4403)
            raise LinkError("invalid or expired pairing code", 4403)
        self._code = None  # single use
        return self._issue("simulator")

    def _issue(self, role: str) -> Device:
        # pairing a new device for a role replaces (unpairs) the previous one
        for tok, d in list(self.devices.items()):
            if d.role == role:
                del self.devices[tok]
        self.holder.pop(role, None)
        dev = Device(str(uuid.uuid4()), role, time.time())
        self.devices[_key(dev.token)] = Device(_key(dev.token), role, dev.paired_at)
        self._save()
        return dev  # the real token goes to the device once; only its fingerprint is kept

    def device(self, token: str | None) -> Device | None:
        return self.devices.get(_key(token))

    def _save(self) -> None:
        if self._store is not None:
            self._store.parent.mkdir(parents=True, exist_ok=True)
            self._store.write_text(json.dumps([d.__dict__ for d in self.devices.values()]), encoding="utf-8")

    def unpair(self, role: str) -> None:
        for tok, d in list(self.devices.items()):
            if d.role == role:
                del self.devices[tok]
        self.holder.pop(role, None)
        self._save()

    # ------------------------------------------------------------------ connections
    def admit(self, client_id: str, role: str, device_token: str | None) -> str | None:
        """Admit a connection. Returns the client_id of an older connection of the same device to replace, if any."""
        if role not in LINK_ROLES or not self.required:
            self.peers[client_id] = Peer(client_id, role, device_token if role in LINK_ROLES else None)
            return None
        dev = self.device(device_token)
        if dev is None or dev.role != role:
            raise LinkError(f"{role.replace('_', ' ')} is not paired", 4401)
        replaced = next((p.client_id for p in self.peers.values() if p.role == role), None)
        held = self.holder.get(role)
        if replaced and held and held != dev.token:
            raise LinkError(f"{role.replace('_', ' ')} role is held by another device", 4409)
        self.holder[role] = dev.token
        self.peers[client_id] = Peer(client_id, role, dev.token)
        return replaced

    def leave(self, client_id: str) -> None:
        p = self.peers.pop(client_id, None)
        if p and p.role in LINK_ROLES and not any(q.role == p.role for q in self.peers.values()):
            self.holder.pop(p.role, None)  # the device keeps its pairing and may reconnect

    def heartbeat(self, client_id: str) -> None:
        if (p := self.peers.get(client_id)) is not None:
            p.last_seen = time.monotonic()

    def ack(self, client_id: str, revision: int) -> bool:
        p = self.peers.get(client_id)
        if p is None or revision <= p.acked_revision:
            return False
        p.acked_revision = revision
        return True

    def timed_out(self) -> list[str]:
        now = time.monotonic()
        return [p.client_id for p in self.peers.values() if now - p.last_seen > TIMEOUT_S]

    # ------------------------------------------------------------------ status
    def status(self, revision: int) -> dict:
        now = time.monotonic()
        roles = {}
        for role in LINK_ROLES:
            p = next((q for q in self.peers.values() if q.role == role), None)
            roles[role] = {"online": p is not None, "paired": any(d.role == role for d in self.devices.values()),
                           "acked_revision": p.acked_revision if p else None,
                           "last_seen_s": round(now - p.last_seen, 1) if p else None}
        sim, gs = roles["simulator"]["online"], roles["ground_station"]["online"]
        if sim and gs:
            synced = all(roles[r]["acked_revision"] is not None and roles[r]["acked_revision"] >= revision for r in LINK_ROLES)
            state = "synchronised" if synced else "synchronising"
        elif sim:
            state = "awaiting_ground_station"
        elif gs:
            state = "awaiting_simulator"
        else:
            state = "no_devices"
        code_active = self._code is not None and now < self._code[1]
        return {"state": state, "revision": revision, "roles": roles, "required": self.required,
                "pairing_code_active": code_active, "heartbeat_s": HEARTBEAT_S, "timeout_s": TIMEOUT_S}
