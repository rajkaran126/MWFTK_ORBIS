# Dual-Device Synchronization (Phase 10P)

- Both Laptop 01 (Space Simulator) and Laptop 02 (Ground Station) consume a single authoritative server state. Neither laptop runs independent physics.
- Clients send `ACK` with the latest received `revision` and `generation`.
- Connection state (`ONLINE` / `DEGRADED` / `OFFLINE`) is tracked separately from synchronization state (`SYNCHRONIZED` / `SYNCHRONIZING` / `DESYNCHRONIZED` / `OFFLINE`).
- Mission-level states: `NO DEVICES CONNECTED`, `AWAITING SPACE SIMULATOR`, `AWAITING GROUND STATION`, `SYNCHRONIZATION IN PROGRESS`, `FULLY SYNCHRONIZED`, `DEGRADED CONNECTION`.
- Network quality categories (derived from measured RTT, heartbeat age, and revision lag — never random/mock):
  - `EXCELLENT`: online, RTT < 50 ms, lag 0
  - `GOOD`: online, RTT < 150 ms
  - `DEGRADED`: online, heartbeat age ≥ 4 s or RTT ≥ 150 ms
  - `UNSTABLE`: online, RTT ≥ 400 ms or revision lag > 5
  - `DISCONNECTED`: offline
- On generation mismatch or stale/dropped socket, clients automatically reconnect with exponential backoff and send `REQUEST_SNAPSHOT`.
