# ORBIS Mission Link — Architecture (Phase 10P)

**Tagline:** Two Devices. One Mission.

Mission Link extends Phase 02's single authoritative FastAPI + WebSocket session (`backend/app/websocket/mission.py`) and Phase 09's `MissionLink` manager (`backend/app/link/manager.py`). No second synchronization system was introduced.

## Core Components

- **Pairing & Role Manager** — `backend/app/link/manager.py`
  - Exclusive `simulator` and `ground_station` roles plus read-only `observer` / `home`.
  - Cryptographically secure 6-digit single-use pairing codes (`secrets.randbelow`), 5-minute default TTL (`PAIR_CODE_TTL_S = 300.0`), stored only as salted SHA-256 verifiers (`_PairingCodeRecord`).
  - Brute-force lockout after 5 wrong guesses (`MAX_CODE_ATTEMPTS = 5`).
  - Device tokens (UUID v4) bound to a single role; transmitted via WebSocket subprotocol (`orbis`, `device.<token>`) so tokens stay out of URLs and access logs.
- **REST API** — `backend/app/api/link.py`
  - Phase 9 endpoints: `/api/link/claim`, `/api/link/code`, `/api/link/pair`, `/api/link/unpair`, `/api/link/status`
  - Phase 10P endpoints: `/api/link/network`, `/api/link/history`, `/api/link/readiness`
  - Mission-scoped aliases: `/api/missions/{mission_id}/{presence,network,readiness,snapshot,pairing-code,devices/release}`
- **WebSocket Transport** — `backend/app/websocket/mission.py` (`/ws/mission/{session_id}`)
  - Application-level `HEARTBEAT` every 2 s, degraded threshold at 4 s, timeout disconnect (`4408`) at 6 s.
  - Revision `ACK` with `generation` tracking and explicit `REQUEST_SNAPSHOT` recovery.
- **Database Schema** — uses the main ORBIS schema in `supabase/migrations/` (no separate Mission Link tables).
  - Pairings are stored as SHA-256 fingerprints in the pairing file (`ORBIS_LINK_STORE`); presence and link events live in memory.
  - Active heartbeats stay in runtime memory; only durable transitions are persisted when Postgres is configured.
- **Frontend Integration** — `frontend/src/providers/MissionProvider.tsx`, `frontend/src/components/MissionLink.tsx`, `frontend/src/types/mission.ts`.
- **LLUVIA Tool Integration** — `backend/app/agent/tools.py`, `backend/app/agent/lluvia.py`, `backend/app/api/live.py`.
