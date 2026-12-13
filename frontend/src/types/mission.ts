// Shared mission protocol types. Mirrors backend/app/schemas/mission.py and sessions/manager.py.
// Frame: ECI (J2000 axes). Units: km, km/s, seconds since scenario epoch.

export type ClientRole = "simulator" | "ground_station" | "home" | "observer";

export type ServerEventType =
  | "SESSION_SNAPSHOT" | "CLIENT_PRESENCE" | "CLOCK_UPDATE" | "STATE_UPDATE" | "SCENARIO_CHANGED"
  | "CONJUNCTION_DETECTED" | "PREDICTION_READY" | "DECISION_UPDATED" | "CANDIDATE_GENERATED"
  | "CANDIDATE_VALIDATED" | "MANOEUVRE_AUTHORISED" | "MANOEUVRE_EXECUTED" | "PRESENTATION_STAGE_CHANGED"
  | "SIMULATION_RESET" | "COMMAND_ACK" | "COMMAND_REJECTED" | "HEARTBEAT" | "ERROR"
  | "CAMERA_REQUESTED" | "EVENT_LOGGED" | "MANOEUVRE_REJECTED"
  | "MODE_CHANGED" | "LIVE_CATALOGUE" | "LIVE_STATE" | "LIVE_SELECTED" | "UI_NAVIGATE"
  | "OPTIMIZATION_READY" | "COUNTERFACTUALS_READY" | "BRANCH_SELECTED" | "SCREENING_READY" | "LIVE_SCREENING"
  | "LIVE_INSPECT" | "LIVE_WHATIF" | "LINK_STATUS" | "LINK_REFUSED"; // ORBIS additions

export type CommandType =
  | "PLAY" | "PAUSE" | "SET_TIME_SCALE" | "LOAD_SCENARIO" | "LOAD_SANDBOX" | "RESET_SCENARIO" | "SEEK_SIMULATION"
  | "SELECT_OBJECT" | "SELECT_CONJUNCTION" | "RUN_PREDICTION" | "SIMULATE_CANDIDATE" | "APPROVE_MANOEUVRE"
  | "REJECT_MANOEUVRE" | "START_PRESENTATION" | "PAUSE_PRESENTATION" | "RESUME_PRESENTATION"
  | "NEXT_PRESENTATION_STAGE" | "REQUEST_CAMERA" | "ASSESS_DECISION" | "EXIT_PRESENTATION"
  | "SET_OPERATING_MODE" | "LIVE_SELECT" | "LIVE_REFRESH"
  | "OPTIMIZE_MANOEUVRE" | "BUILD_COUNTERFACTUALS" | "SELECT_BRANCH" | "RUN_SCREENING" | "LIVE_SCREEN" | "LIVE_INSPECT" | "LIVE_WHATIF";

export const TIME_SCALES = [1, 10, 60, 600, 3600] as const;

export interface ServerEvent<P = any> {
  type: ServerEventType;
  session_id?: string;
  generation?: number;
  revision?: number;
  seq?: number;
  server_time?: number; // unix seconds
  payload: P;
}

export type Presence = Partial<Record<ClientRole, number>>;
export type Vec3 = [number, number, number];

export interface Clock { sim_time: number; time_scale: number; running: boolean; duration: number | null }
export interface ObjectState { object_id: string; r_km: Vec3; v_km_s: Vec3 }
export interface OrbitSummary {
  altitude_km: number; speed_km_s: number; inclination_deg: number; eccentricity: number;
  semi_major_axis_km: number | null; period_s: number | null;
}
export interface ObjectMeta { object_id: string; name: string; role: "primary" | "secondary"; model: string; summary: OrbitSummary }
export interface ScenarioInfo {
  scenario_id: string; name: string; category: string; description: string; epoch_utc: string;
  duration_s: number; design_tca_s: number; design_miss_km: number; provenance: string; notes: string[];
  covariance?: { primary_sigma_rtn_km: Vec3; secondary_sigma_rtn_km: Vec3; hard_body_radius_km: number; provenance: string } | null;
}
export interface MissionEvent { event_id?: number; kind: string; message: string; wall_time: number; sim_time: number; generation: number; scenario_id: string | null; [k: string]: unknown }

export interface Conjunction {
  conjunction_id: string; primary: string; secondary: string; tca_s: number; miss_km: number; rel_speed_km_s: number;
  rtn_km: Vec3; r_primary_km: Vec3; r_secondary_km: Vec3; window_s: [number, number]; method: string;
  at_window_edge: boolean; provenance: string; collision_probability: number | null; collision_probability_note: string;
  range_profile: [number, number][]; // [sim_time_s, range_km]
}
export interface PredictionSummary {
  prediction_id: string; created_at: number; event_id: number; horizon_days: number; split: string; in_sample: boolean;
  selected_model: string; model_version: string; predicted_final_log10_risk: number; danger_probability_calibrated: number;
  flag_dangerous: boolean; n_eligible_cdms: number; retrospective_final_log10_risk: number; selected_test_pr_auc?: number;
}
export type DecisionOutcome = "MANOEUVRE_ASSESSMENT" | "NO_MANOEUVRE" | "HUMAN_REVIEW";
export interface DecisionReason { check: string; status: "pass" | "fail" | "info" | "escalate"; detail: string }
export interface Decision {
  decision_id: string; created_at: number; sim_time: number; generation: number; scenario_id: string | null;
  outcome: DecisionOutcome; reasons: DecisionReason[]; authorisation: string; policy: Record<string, number | boolean>;
  evidence: {
    physical: { conjunction_id: string; miss_km: number; tca_s: number; collision_probability: number | null; collision_probability_note?: string } | null;
    model: (Partial<PredictionSummary> & { pairing: string }) | null;
  };
}
export interface Constraint { constraint: string; passed: boolean; value: unknown; limit: unknown; detail: string }
export type CandidateStatus = "validated" | "rejected_by_validation" | "approved" | "executed" | "rejected_by_operator" | "invalidated" | "aborted";
export interface Candidate {
  candidate_id: string; created_at: number; generation: number; status: CandidateStatus; status_detail?: string;
  initial_state_ref: { object_id: string; fingerprint: string; revision: number; ref_time_s: number };
  manoeuvre_time_s: number; delta_v_m_s: number; delta_v_rtn_m_s: Vec3; delta_v_eci_m_s: Vec3; reference_frame: string;
  original: { miss_km: number; tca_s: number; collision_probability: number | null };
  revised: { miss_km: number; tca_s: number; rel_speed_km_s: number; rtn_km: Vec3; collision_probability: number | null; collision_probability_note: string };
  validation: { check: string; passed: boolean; detail: string }[]; constraints: Constraint[];
  validation_scope: string; propagation: string; trajectory: Vec3[];
}
export interface ManoeuvreRecord {
  candidate_id: string; executed_sim_time_s: number; executed_at: number; delta_v_m_s: number; delta_v_rtn_m_s: Vec3;
  miss_before_km: number; miss_after_km: number; predicted_miss_km: number; tca_after_s: number;
  collision_probability_after: number | null; generation: number; note: string; delta_v_eci_m_s?: Vec3;
}
export type PresentationStage = "READY" | "INTRO" | "CONJUNCTION" | "PREDICTION" | "CANDIDATE_VALIDATION" | "AWAITING_APPROVAL"
  | "SIMULATED_EXECUTION" | "RESULTS" | "ALTERNATIVE_SCENARIOS" | "COMPLETE";
export interface ReadinessCheck { check: string; status: "ok" | "warn" | "fail"; detail: string; ms: number }
export interface AlternativeOutcome {
  scenario_id: string; name: string; outcome: DecisionOutcome; miss_km: number; tca_s: number;
  collision_probability: number | null; collision_probability_note: string; reasons: DecisionReason[];
}
export interface Presentation {
  active: boolean; state: PresentationStage; run_id: string | null; paused: boolean; finished: boolean;
  started_at?: number; stage_elapsed_s?: number; active_elapsed_s?: number; target_total_s?: number;
  durations?: Record<string, number | null>; stage_log?: { state: PresentationStage; at_active_s: number; at_wall_s: number }[];
  readiness?: ReadinessCheck[]; prediction?: (PredictionSummary & { selection?: string }) | null; prediction_note?: string | null;
  candidate_a?: string | null; candidate_b?: string | null; alternatives?: AlternativeOutcome[] | null;
  execution?: ManoeuvreRecord | null;
  measured?: { active_s: number; wall_s: number; awaiting_approval_s: number; target_s: number } | null;
}
export type OperatingMode = "simulation" | "live_monitoring";
export type Freshness = "fresh" | "aging" | "stale" | "future_epoch";
/** Object in an upcoming Space-Track debris conjunction (Pc is Space-Track's published value). */
export interface DebrisWatchRole { role: "debris" | "threatened"; tier: "HIGH" | "ELEVATED" | "MONITOR"; partner: string; tca: string; pc: number | null; sources: string[] }
export interface LiveEntry {
  norad_id: number; name: string; class: string; groups: string[]; cospar_id: string | null; debris_watch?: DebrisWatchRole | null;
  element_set: { format: "OMM" | "TLE"; epoch_utc: string; version: string; mean_motion_rev_day: number; eccentricity: number; inclination_deg: number };
  epoch_age_days: number; freshness: Freshness; provenance: "published_orbital_elements";
  satcat: { OBJECT_TYPE?: string; OPS_STATUS_CODE?: string; OWNER?: string; LAUNCH_DATE?: string; LAUNCH_SITE?: string; RCS?: string } | null;
}
export interface LiveFeed { group: string; records: number; source: string; fetched_at: number | null; age_s: number | null; error: string | null; satcat_source: string; satcat_error: string | null }
export interface LiveMeta {
  available: boolean; catalogue_version?: string | null; objects?: number; classes?: Record<string, number>; class_colors?: Record<string, string>;
  freshness?: Record<string, number>; freshness_rule?: string; feeds?: LiveFeed[]; provider?: { throttled_until: number | null; feeds_on_hold: Record<string, number> };
  loaded_at?: number | null; loading?: boolean; attribution?: { source: string; use: string; terms: string }[];
  debris_watch?: { objects: number; source: string; note: string };
  selected?: number | null; selected_entry?: LiveEntry | null; track?: Vec3[]; track_provenance?: string; entries?: LiveEntry[];
  ground_track?: [number, number][];
  passes?: { observer: { lat_deg: number; lon_deg: number }; observer_name?: string; min_elevation_deg: number; window_hours: number; method: string;
    passes: { rise_utc: string; peak_utc: string; set_utc: string; max_elevation_deg: number; duration_s: number; satellite_sunlit_at_peak: boolean | null }[] };
  screening?: LiveScreening | null;
  inspect?: LiveInspect | null;
  whatif?: LiveWhatIf | null;
}
export interface NearObject { norad_id: number; name: string; class: string; distance_km: number; relative_speed_km_s: number; r_km: Vec3 }
export interface LiveScreening {
  selected: number; window_hours: number; step_s: number; report_threshold_km: number; population: number; computed_utc: string; seconds: number;
  method: string; disclaimer: string; co_located: { norad_id: number; name: string; max_separation_km: number }[];
  events: { norad_id: number; name: string; class: string; tca_utc: string; miss_km: number; element_ages_days: number[] }[];
}
export interface InspectPair {
  arc_a?: Vec3[]; arc_b?: Vec3[];
  a: number; b: number; name_a: string; name_b: string; tca_utc: string; miss_km: number; rel_speed_km_s: number;
  r_a_tca_km: Vec3; r_b_tca_km: Vec3; current_distance_km: number; window_hours: number;
  where?: { latitude_deg: number; longitude_deg: number; altitude_km: number };
}
export interface LiveInspect { tracks?: Record<string, Vec3[]>; norad_ids: number[]; pairs: InspectPair[]; computed_utc: string; method: string; disclaimer: string; seconds: number }
export interface WhatIfOutcome { miss_km: number; tca_utc: string; r_a_tca_km: Vec3; r_b_tca_km: Vec3 }
export interface LiveWhatIf {
  id: string; primary: number; secondary: number; name_primary: string; name_secondary: string; burn_utc: string;
  dv_rtn_m_s: Vec3; dv_m_s: number; original: WhatIfOutcome; revised: WhatIfOutcome | null; sgp4_reference: { miss_km: number; tca_utc: string };
  twin_vs_sgp4_km: number; representative: boolean; trajectory_original: Vec3[]; trajectory_revised: Vec3[];
  constraints: { constraint: string; passed: boolean; detail: string }[]; method: string; disclaimer: string; seconds: number;
}
export interface LinkRole {
  online: boolean;
  paired: boolean;
  acked_revision: number | null;
  last_seen_s: number | null;
  device_name?: string | null;
  connection_state?: "ONLINE" | "DEGRADED" | "OFFLINE";
  sync_state?: "SYNCHRONIZED" | "SYNCHRONIZING" | "DESYNCHRONIZED" | "OFFLINE";
  applied_revision?: number | null;
  revision_lag?: number | null;
  rtt_ms?: number | null;
  rtt_p50_ms?: number | null;
  rtt_p95_ms?: number | null;
  clock_offset_ms?: number | null;
  clock_offset_note?: string | null;
  reconnect_count?: number;
  network_quality?: "EXCELLENT" | "GOOD" | "DEGRADED" | "UNSTABLE" | "DISCONNECTED";
  messages_received?: number;
}
export interface LinkStatus {
  state: "synchronised" | "synchronising" | "awaiting_ground_station" | "awaiting_simulator" | "no_devices";
  mission_state?: string;
  connected_count?: number;
  expected_count?: number;
  all_systems_go?: boolean;
  revision: number;
  generation?: number | null;
  roles: { simulator: LinkRole; ground_station: LinkRole };
  required: boolean;
  pairing_code_active: boolean;
  pairing_code_ttl_s?: number;
  heartbeat_s: number;
  degraded_s?: number;
  timeout_s: number;
  server_time?: string;
}
export interface LiveEstimate {
  norad_id: number; name: string; utc: string; provenance: "propagated_estimate"; r_km: Vec3; v_km_s: Vec3; frame: string;
  latitude_deg: number; longitude_deg: number; altitude_km: number; speed_km_s: number; element_set_version: string;
  epoch_age_days: number; freshness: Freshness; accuracy_note: string;
}
export interface IssTelemetry {
  enabled?: boolean; status: "disabled" | "idle" | "connecting" | "live" | "no_signal"; detail?: string; source?: string;
  joints?: Record<string, { value_deg: number; feed_time_ms: number | null; received_at: number; label: string }>; signal_age_s?: number | null;
}
/** Geocentric planet positions, au, ECI J2000 axes. */
export type PlanetPositions = Record<string, Vec3>;
export interface LiveStatePayload {
  utc: string; unix: number; catalogue_version: string; gmst_rad: number; sun_eci: Vec3; moon_eci_km: Vec3; planets_eci_au?: PlanetPositions; provenance: string; method: string;
  r_km: (number | null)[]; v_km_s: (number | null)[]; selected: LiveEstimate | null; iss_telemetry: IssTelemetry; nearest?: NearObject[];
}
export interface DecisionState {
  decisions: Decision[]; candidates: Candidate[]; manoeuvres: ManoeuvreRecord[]; dv_used_m_s: number; policy: Record<string, number | boolean>;
}
export interface CameraRequest { mode: string; command_id: string; sim_time: number }
export interface Orientation { gmst_rad: number; sun_eci: Vec3; moon_eci_km?: Vec3; planets_eci_au?: PlanetPositions }

export interface SessionSnapshot {
  session_id: string; generation: number; revision: number; seq: number; created_at: number;
  presence: Presence; client_id?: string; role?: ClientRole;
  frame: { name: string; position_unit: string; velocity_unit: string; time: string };
  scenario: ScenarioInfo | null;
  scenarios: { scenario_id: string; name: string; category: string }[];
  objects_meta: ObjectMeta[];
  trajectories: Record<string, Vec3[]>;
  selected_object: string | null;
  conjunction: Conjunction | null;
  selected_conjunction: string | null;
  camera_request: CameraRequest | null;
  predictions: PredictionSummary[];
  events: MissionEvent[];
  presentation?: Presentation;
  operating_mode?: OperatingMode; live?: LiveMeta;
  optimization?: unknown; counterfactuals?: { branches: { branch_id: string; candidate_id: string | null; kind: string }[] } | null;
  selected_branch?: string | null; screening?: unknown;
  decisions?: Decision[]; candidates?: Candidate[]; manoeuvres?: ManoeuvreRecord[]; dv_used_m_s?: number; policy?: Record<string, number | boolean>;
  gmst_rad?: number;
  sun_eci?: Vec3;
  moon_eci_km?: Vec3;
  planets_eci_au?: PlanetPositions;
  clock: Clock;
  objects: ObjectState[];
}

export type ConnectionState = "connecting" | "open" | "reconnecting" | "closed";

export interface CommandResult { ok: boolean; type: CommandType; reason?: string; duplicate?: boolean }

export interface MissionState {
  connection: ConnectionState;
  stale: boolean; // no authoritative update recently — controls are disabled, state shown as stale
  session: SessionSnapshot | null;
  presence: Presence;
  latencyMs: number | null; // half heartbeat round trip
  clockOffsetMs?: number | null; // NTP-inspired clock offset estimate (ms)
  lastMessageAt: number | null;
  clock: Clock | null;
  objects: ObjectState[];
  stateReceivedAt: number | null; // performance.now() when `objects` arrived (for interpolation)
  serverTime: number | null;
  orientation: Orientation | null; // Earth rotation + Sun direction at the sample time
  seq: number;
  lastCommand: CommandResult | null;
  presentationAt?: number | null;
  live?: { payload: LiveStatePayload; receivedAt: number; prev?: LiveStatePayload } | null; // authoritative SGP4 samples (1 Hz)
  navigate?: { page: string; at: number } | null;
  link?: LinkStatus | null; // Mission Link status from the server
  linkRefused?: { reason: string; code: number } | null; // this device is not paired / role held elsewhere
  secondary?: { object_id: string; r_km: Vec3 }[]; // screened synthetic secondary objects (server positions) // performance.now() when the presentation state last arrived (local stage-timer extrapolation)
}
