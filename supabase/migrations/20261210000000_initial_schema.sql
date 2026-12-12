-- ORBIS initial schema. Applies to Supabase PostgreSQL or plain local PostgreSQL.
-- Provenance columns distinguish historical CDM data from synthetic simulation data.

create extension if not exists pgcrypto;

do $$ begin
  create type data_provenance as enum ('historical_cdm', 'synthetic_scenario', 'tle', 'operator', 'system');
exception when duplicate_object then null; end $$;

create table if not exists mission_sessions (
  id              text primary key,
  generation      integer not null default 1,
  status          text not null default 'active',
  mode            text not null default 'research' check (mode in ('research', 'presentation')),
  created_at      timestamptz not null default now(),
  updated_at      timestamptz not null default now()
);

create table if not exists scenarios (
  id              text primary key,
  name            text not null,
  category        text not null check (category in ('high_risk', 'low_risk', 'uncertain_risk', 'custom')),
  provenance      data_provenance not null default 'synthetic_scenario',
  description     text,
  initial_epoch   timestamptz,
  definition      jsonb not null,                 -- initial conditions; frame + units documented inside
  created_at      timestamptz not null default now()
);

create table if not exists tracked_objects (
  id              uuid primary key default gen_random_uuid(),
  scenario_id     text not null references scenarios(id) on delete cascade,
  object_key      text not null,
  name            text not null,
  role            text not null check (role in ('primary', 'secondary')),
  provenance      data_provenance not null,
  tle_line1       text,
  tle_line2       text,
  state_vector    jsonb,                          -- {frame, epoch, r_km[3], v_km_s[3]}
  hard_body_radius_m double precision,
  unique (scenario_id, object_key)
);

create table if not exists conjunction_events (
  id              uuid primary key default gen_random_uuid(),
  session_id      text references mission_sessions(id) on delete cascade,
  scenario_id     text references scenarios(id) on delete set null,
  generation      integer not null,
  primary_object  uuid references tracked_objects(id),
  secondary_object uuid references tracked_objects(id),
  tca             timestamptz,
  miss_distance_km double precision,
  relative_speed_km_s double precision,
  provenance      data_provenance not null,
  detected_at     timestamptz not null default now()
);
create index if not exists conjunction_events_session_idx on conjunction_events(session_id, generation);

create table if not exists cdm_records (
  id              bigserial primary key,
  dataset_version text not null,
  event_id        text not null,                  -- ESA Kelvins event identifier
  time_to_tca_days double precision not null,     -- positive = before TCA
  log10_risk      double precision,               -- dataset stores log10(Pc); never treated as raw Pc
  miss_distance_m double precision,
  relative_speed_m_s double precision,
  features        jsonb not null,                 -- remaining raw CDM fields
  provenance      data_provenance not null default 'historical_cdm',
  imported_at     timestamptz not null default now()
);
create index if not exists cdm_records_event_idx on cdm_records(dataset_version, event_id, time_to_tca_days desc);

create table if not exists model_registry (
  id              text primary key,
  version         text not null,
  model_type      text not null,                  -- baseline | xgboost | lstm | gru | hybrid
  dataset_version text not null,
  horizons_days   double precision[] not null,
  feature_schema  jsonb not null,
  training_config jsonb not null,
  risk_representation text not null,
  calibration_method text,
  metrics         jsonb,                          -- only actually measured values
  thresholds      jsonb,
  artifact_path   text not null,
  is_deployed     boolean not null default false,
  created_at      timestamptz not null default now(),
  unique (id, version)
);

create table if not exists risk_predictions (
  id              uuid primary key default gen_random_uuid(),
  session_id      text references mission_sessions(id) on delete cascade,
  cdm_event_id    text,
  model_id        text not null references model_registry(id),
  model_version   text not null,
  horizon_days    double precision not null,
  n_eligible_cdms integer not null,
  predicted_log10_risk double precision,
  calibrated_danger_probability double precision,
  is_fallback     boolean not null default false,
  explanation     jsonb,
  created_at      timestamptz not null default now()
);
create index if not exists risk_predictions_session_idx on risk_predictions(session_id, created_at);

create table if not exists decision_records (
  id              uuid primary key default gen_random_uuid(),
  session_id      text references mission_sessions(id) on delete cascade,
  generation      integer not null,
  prediction_id   uuid references risk_predictions(id),
  conjunction_id  uuid references conjunction_events(id),
  outcome         text not null check (outcome in ('MANOEUVRE_ASSESSMENT', 'NO_MANOEUVRE', 'HUMAN_REVIEW')),
  rationale       jsonb not null,
  policy_version  text not null,
  created_at      timestamptz not null default now()
);

create table if not exists manoeuvre_candidates (
  id              uuid primary key default gen_random_uuid(),
  session_id      text references mission_sessions(id) on delete cascade,
  generation      integer not null,
  conjunction_id  uuid references conjunction_events(id),
  decision_id     uuid references decision_records(id),
  burn_epoch      timestamptz not null,
  frame           text not null,                  -- e.g. RTN
  delta_v_m_s     double precision[3] not null,
  original_miss_km double precision,
  revised_miss_km double precision,
  original_tca    timestamptz,
  revised_tca     timestamptz,
  validation      jsonb,
  status          text not null default 'generated'
                  check (status in ('generated', 'validated', 'rejected', 'approved', 'executed', 'invalidated')),
  approved_by     text,
  approved_at     timestamptz,
  executed_at     timestamptz,
  created_at      timestamptz not null default now()
);
-- Execution idempotency: executed_at may be set only once (enforced in code + this check).
alter table manoeuvre_candidates drop constraint if exists executed_requires_approval;
alter table manoeuvre_candidates add constraint executed_requires_approval
  check (status <> 'executed' or (approved_at is not null and executed_at is not null));

create table if not exists simulation_runs (
  id              uuid primary key default gen_random_uuid(),
  session_id      text references mission_sessions(id) on delete cascade,
  scenario_id     text references scenarios(id),
  generation      integer not null,
  started_at      timestamptz not null default now(),
  ended_at        timestamptz,
  sim_epoch_start timestamptz,
  notes           text
);

create table if not exists simulation_events (
  id              bigserial primary key,
  session_id      text references mission_sessions(id) on delete cascade,
  run_id          uuid references simulation_runs(id) on delete cascade,
  generation      integer not null,
  revision        integer not null,
  event_type      text not null,
  sim_time        timestamptz,
  payload         jsonb not null default '{}',
  created_at      timestamptz not null default now()
);
create index if not exists simulation_events_session_idx on simulation_events(session_id, created_at);

create table if not exists audit_logs (
  id              bigserial primary key,
  session_id      text,
  actor_role      text not null,
  actor_id        text,
  action          text not null,
  command_id      text,
  accepted        boolean not null,
  reason          text,
  payload         jsonb not null default '{}',
  created_at      timestamptz not null default now()
);
create index if not exists audit_logs_session_idx on audit_logs(session_id, created_at);
create unique index if not exists audit_logs_command_idx on audit_logs(command_id) where command_id is not null and accepted;

insert into mission_sessions (id) values ('orbis-default') on conflict do nothing;
