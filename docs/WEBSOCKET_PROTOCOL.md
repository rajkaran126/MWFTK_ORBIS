# WebSocket Protocol (Phase 10P)

Endpoint: `WS /ws/mission/{session_id}?role=simulator|ground_station|home|observer`
Subprotocol: `vyoma`, `device.<uuid-token>` (keeps device tokens out of query strings and access logs).

## Envelope (server → client)
```json
{ "type": "...", "session_id": "...", "generation": 1, "revision": 42, "seq": 100, "server_time": 0.0, "payload": {} }
```

## Key Client → Server Messages
- `HEARTBEAT`: `{ type, client_ts, client_epoch_ms, rtt_ms?, clock_offset_ms?, applied_revision?, generation? }`
- `ACK`: `{ type, revision, generation }`
- `REQUEST_SNAPSHOT`: `{ type }`
- Validated mission commands (`PLAY`, `PAUSE`, `LOAD_SCENARIO`, `LIVE_SELECT`, `APPROVE_MANOEUVRE`, etc.)

## Key Server → Client Messages
- `SESSION_SNAPSHOT` (includes initial `link` status)
- `HEARTBEAT` (echoes `client_ts` and `client_epoch_ms`, returns `server_ts_ms` for NTP-inspired offset estimation)
- `LINK_STATUS` (mission state, `connected_count`, `all_systems_go`, per-role `connection_state`, `sync_state`, `network_quality`, `rtt_ms`, `rtt_p50_ms`, `rtt_p95_ms`, `clock_offset_ms`, `revision_lag`, `reconnect_count`)
- `LINK_REFUSED` (`4401` unpaired, `4403` forbidden, `4409` role held by another device)
- `CLIENT_PRESENCE`, `STATE_UPDATE`, `COMMAND_ACK`, `COMMAND_REJECTED`, `EVENT_LOGGED`, `ERROR`
