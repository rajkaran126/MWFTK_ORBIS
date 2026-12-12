-- ORBIS: lock every table to the server. Row Level Security with no policies means the public "anon"/"publishable"
-- key can read or write nothing; the server's secret key (SUPABASE_SERVICE_ROLE_KEY) bypasses RLS.
-- Run after 20261210000000_initial_schema.sql.
alter table mission_sessions     enable row level security;
alter table scenarios            enable row level security;
alter table tracked_objects      enable row level security;
alter table conjunction_events   enable row level security;
alter table cdm_records          enable row level security;
alter table model_registry       enable row level security;
alter table risk_predictions     enable row level security;
alter table decision_records     enable row level security;
alter table manoeuvre_candidates enable row level security;
alter table simulation_runs      enable row level security;
alter table simulation_events    enable row level security;
alter table audit_logs           enable row level security;
