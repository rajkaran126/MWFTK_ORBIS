# Device Pairing (Phase 10P)

1. Ground Station (Laptop 02) claims its role via `POST /api/link/claim` with `VYOMA_OPERATOR_TOKEN` (verified with `hmac.compare_digest`) and receives a UUID device token bound to `ground_station`.
2. Ground Station calls `POST /api/link/code` (or `POST /api/missions/{mission_id}/pairing-code`) to issue a 6-digit single-use pairing code valid for 300 s (5 minutes). Only a salted SHA-256 verifier is stored on the server.
3. Space Simulator (Laptop 01) enters the code or opens `/simulator?pair=<code>` and redeems it via `POST /api/link/pair`.
4. Wrong guesses increment the attempt counter; after 5 failed attempts the code is voided (`CODE_VOIDED`) and a new code must be issued.
5. Reconnecting a previously paired device with its valid UUID token replaces its stale socket (`4000`) without requiring a new code. A different device requesting an occupied role is refused (`4409`).
6. Pairing codes and URLs never carry permanent access tokens, Gemini keys, or Supabase service-role keys.
