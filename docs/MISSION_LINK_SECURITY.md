# Mission Link Security (Phase 10P)

- Operator secret (`VYOMA_OPERATOR_TOKEN`) stays server-side and is checked with constant-time comparison (`hmac.compare_digest`).
- Pairing codes are generated with `secrets.randbelow(1_000_000)`, expire in 5 minutes, are single-use, are voided after 5 wrong guesses, and are stored only as salted SHA-256 verifiers.
- Device bearer tokens travel in WebSocket `Sec-WebSocket-Protocol` headers, not query strings; event logs record only an 8-character prefix (`device_id[:8]`).
- Exclusive role enforcement prevents unauthorized role takeover (`4409`) and binds every token to a single role.
- Row Level Security policies in `supabase/migrations/20261212000000_mission_link.sql` restrict access to mission owners and registered devices.
- Secrets (`VYOMA_GEMINI_API_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, operator token) are never exposed to the browser or QR links.
