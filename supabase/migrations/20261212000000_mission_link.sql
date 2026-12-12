-- VYOMA Phase 10P: Mission Link schema (Supabase PostgreSQL / local PostgreSQL).
-- Extends existing mission_sessions table without breaking Phase 00-10 migrations.
-- High-frequency heartbeats are NOT written to Postgres; only meaningful state transitions
-- and periodic checkpoints are persisted.

alter table mission_sessions
  add column if not exists owner_id uuid,
  add column if not exists mission_name text not null default 'VYOMA Mission',
  add column if not exists current_state_revision integer not null default 0;

create table if not exists mission_devices (
  device_id              uuid primary key default gen_random_uuid(),
  authenticated_user_id  uuid,
  device_name            text not null default '',
  device_role            text not null check (device_role in ('simulator', 'ground_station', 'observer')),
  mission_id             text not null references mission_sessions(id) on delete cascade,
  registration_timestamp timestamptz not null default now(),
  last_seen_timestamp    timestamptz not null default now(),
  role_ownership_status  text not null default 'active' check (role_ownership_status in ('active', 'released', 'revoked'))
);
create index if not exists mission_devices_mission_role_idx
  on mission_devices(mission_id, device_role) where role_ownership_status = 'active';

create table if not exists mission_pairing_codes (
  pairing_id              uuid primary key default gen_random_uuid(),
  mission_id              text not null references mission_sessions(id) on delete cascade,
  protected_code_verifier text not null,              -- SHA-256 salted verifier; never store plaintext codes
  created_at              timestamptz not null default now(),
  expires_at              timestamptz not null,
  redeemed_at             timestamptz,
  redemption_status       text not null default 'active'
                          check (redemption_status in ('active', 'redeemed', 'expired', 'voided', 'revoked'))
);
create index if not exists mission_pairing_codes_mission_idx
  on mission_pairing_codes(mission_id, redemption_status, expires_at);

create table if not exists mission_connection_events (
  event_id           uuid primary key default gen_random_uuid(),
  mission_id         text not null references mission_sessions(id) on delete cascade,
  device_id          uuid references mission_devices(device_id) on delete set null,
  event_type         text not null,
  event_timestamp    timestamptz not null default now(),
  relevant_metadata  jsonb not null default '{}'
);
create index if not exists mission_connection_events_mission_idx
  on mission_connection_events(mission_id, event_timestamp desc);

-- Row Level Security (Supabase). Server uses service_role key (server-side only);
-- authenticated clients only access missions they own or are registered on.
alter table mission_sessions enable row level security;
alter table mission_devices enable row level security;
alter table mission_pairing_codes enable row level security;
alter table mission_connection_events enable row level security;

drop policy if exists mission_sessions_member_read on mission_sessions;
create policy mission_sessions_member_read on mission_sessions
  for select using (
    owner_id = auth.uid()
    or exists (
      select 1 from mission_devices d
      where d.mission_id = mission_sessions.id
        and d.authenticated_user_id = auth.uid()
        and d.role_ownership_status = 'active'
    )
  );

drop policy if exists mission_devices_member_read on mission_devices;
create policy mission_devices_member_read on mission_devices
  for select using (
    authenticated_user_id = auth.uid()
    or exists (
      select 1 from mission_sessions s
      where s.id = mission_devices.mission_id
        and s.owner_id = auth.uid()
    )
  );

drop policy if exists mission_pairing_codes_owner_only on mission_pairing_codes;
create policy mission_pairing_codes_owner_only on mission_pairing_codes
  for all using (
    exists (
      select 1 from mission_sessions s
      where s.id = mission_pairing_codes.mission_id
        and s.owner_id = auth.uid()
    )
  );

drop policy if exists mission_connection_events_member_read on mission_connection_events;
create policy mission_connection_events_member_read on mission_connection_events
  for select using (
    exists (
      select 1 from mission_sessions s
      where s.id = mission_connection_events.mission_id
        and s.owner_id = auth.uid()
    )
    or exists (
      select 1 from mission_devices d
      where d.mission_id = mission_connection_events.mission_id
        and d.authenticated_user_id = auth.uid()
        and d.role_ownership_status = 'active'
    )
  );
