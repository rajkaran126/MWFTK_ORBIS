// Typed REST helpers for the historical CDM / model API. Errors surface the server's message.
export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(path, { headers: { "Content-Type": "application/json" }, ...init });
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(body.detail ?? `HTTP ${r.status}`);
  return body as T;
}

export interface CdmEventRow { event_id: number; split: string; n_cdm: number; final_risk: number; final_ttca: number; high_risk: boolean; c_object_type: string; target_reliable: boolean;
  recommendation_48h?: { outcome: string; confidence: "High" | "Medium" | "Low"; danger_probability_calibrated: number } | null }
export interface CdmPoint { time_to_tca: number; risk: number; miss_distance: number | null; relative_speed: number | null; max_risk_estimate: number | null; c_sigma_r: number | null; t_sigma_r: number | null; eligible: boolean }
export interface CdmHistory { event_id: number; split: string; c_object_type: string; horizon_days: number; final_risk: number; high_risk: boolean; target_reliable: boolean; cdms: CdmPoint[] }
export interface ModelOut { label: string; predicted_final_log10_risk: number | null; raw_score: number; danger_probability_calibrated: number; threshold: number; flag_dangerous: boolean; calibration_method: string; test_pr_auc: number }
export interface Prediction {
  prediction_id: string; event_id: number; horizon_days: number; split: string; in_sample: boolean; n_eligible_cdms: number; n_total_cdms: number;
  eligible_time_to_tca: number[]; eligible_risk: number[]; models: Record<string, ModelOut>; selected_model: string; regression_model?: string; model_version: string; dataset_version: string;
  explanation: { target: string; bias: number; explains_model?: string; top: { feature: string; contribution: number; value: number | null; kind: string }[] } | null;
  xray: { hidden_states: number[][]; attribution: number[]; model: string };
  retrospective: { final_reported_log10_risk: number; final_cdm_time_to_tca: number; dangerous: boolean; note: string };
  representation: { risk: string; regression_floor: number; danger_probability: string };
  point_forecast_log10?: number; point_forecast_source?: string;
  uncertainty?: { lower_log10: number; upper_log10: number; anchored_on?: string; nominal_coverage: number; measured_test_coverage: number; method: string; model_version: string; note: string } | null;
  data_quality?: { n_eligible_cdms: number; completeness: number; latest_eligible_time_to_tca_days: number; earliest_eligible_time_to_tca_days: number;
    warnings: string[]; low_confidence: boolean; novelty: { anomaly_score: number; novel: boolean; note: string } | null };
  shadow?: { flags: Record<string, boolean>; agree: boolean; flagged_by: string[]; note: string };
  cost_policy?: { outcome: string; t_alert: number; t_clear: number; use_uncertainty: boolean; weights: Record<string, number>; note: string;
    test_metrics: Record<string, unknown> } | null;
  recommendation?: { outcome: string; confidence: "High" | "Medium" | "Low"; danger_probability_calibrated: number; model: string;
    reasons: string[]; note: string;
    measured_on_test: { n: number; auto_decided: number; correct_rate: number | null; missed_dangerous: number; referrals: number; referrals_dangerous: number } | null } | null;
}
