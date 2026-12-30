export type Range = [number, number] | null
export interface ModelTotals {
  expected_kwh: number; measured_kwh: number; signed_gap_kwh: number; shortfall_kwh: number; relative_gap_pct: number | null
  revenue_exposure: number | null; expected_range_kwh: Range; shortfall_range_kwh: Range; exposure_range: Range
}
export interface ReviewEvent {
  rank: number; start: string; end: string; confirmed_at: string; rule: string; flag: string; intervals: number; daylight_hours: number; days: number
  expected_kwh: number; measured_kwh: number; gap_kwh: number; gap_low_kwh: number | null; gap_high_kwh: number | null; mean_ghi: number; next_check: string
}
export interface Feed {
  id: number; kind: string; origin: string; source: string; evidence_type: string | null; sha256: string; interval_minutes: number; observed_start: string
  observed_end: string; rows: number; retrieved_at: string; age_seconds: number; licence: string | null; licence_url: string | null; citation: string | null
  attribution_url: string | null; time_convention: string | null; measurement_boundary: string | null; notes: string[]; rejected_count: number
  rejected: { row: number; timestamp: string; value: string; reason: string }[]
}
export interface PlantSpec {
  name: string; latitude: number; longitude: number; timezone: string; dc_kwp: number; ac_limit_kw: number; tilt: number; azimuth: number; mounting: string
  losses?: Record<string, number>; tariff: number | null; tariff_note?: string | null; currency: string; installed_on?: string | null; module_manufacturer?: string | null; module_model?: string | null; module_count?: number | null; module_watts?: number | null; gamma_pdc?: number; inverter_manufacturer?: string | null; inverter_model?: string | null; inverter_efficiency?: number; installation_cost?: number | null
}
export interface Plant extends PlantSpec {
  id: number; slug: string; version: number; demo: boolean; synthetic: boolean; archived: boolean; hourly: boolean
  runs: { id: string; start: string; end: string; baseline: boolean; events: number }[]
}
export interface ScenarioChange { kind: string; percent?: number; start: string; end: string; rows_changed: number; energy_before_kwh: number; energy_after_kwh: number }
export interface Result {
  interval_minutes: number; days: number; models: { physics: ModelTotals; ml?: ModelTotals }; primary_model: 'physics' | 'ml'; primary_rule: string; events: ReviewEvent[]
  rule_counts: Record<string, { events: number; flagged_intervals: number; gap_kwh: number }>; sensor_gaps: { start: string; end: string; intervals: number; reason: string }[]
  quality: { daylight_intervals: number; comparable_daylight: number; coverage_pct: number; status_counts: Record<string, number>; night_intervals: number; measured_daytime_zero: number; near_ac_limit_pct: number }
  ml_suppressed_reason: string | null; scenario_changes: ScenarioChange[] | null
}
export interface Run {
  id: string; plant_id: number; plant_name: string; plant_slug: string; plant_version: number; timezone: string; mode: 'replay' | 'connected' | 'scenario'; mode_label: string
  simulated: boolean; synthetic: boolean; status: string; progress: number; stage: string; error: { code: string; message: string } | null; baseline: boolean; start: string; end: string
  params: { min_run: number; fixed_pct: number }; code_version: string; created_at: string; parent_run_id: string | null
  financial: { tariff: number | null; currency: string; tariff_note?: string | null }; plant: PlantSpec & { total_loss_pct: number; losses: Record<string, number>; ac_limit_note?: string }
  feeds: { meter: Feed; weather: Feed }; scenario?: { id: number; name: string; base_run_id: string }; result?: Result
}
export interface Series { run_id: string; timezone: string; interval_minutes: number; time: number[]; series: Record<string, (number | null)[]> & { status?: string[] } }
export interface Metrics { n: number; mae_kw: number; rmse_kw: number; bias_kw: number; coverage_pct: number; mean_band_width_kw: number }
export interface Evaluation {
  test_period: [string, string]; all_daylight: Record<'physics' | 'ml', Metrics>; excluding_labelled_outage: Record<'physics' | 'ml', Metrics>
  observed_alert_frequency_outside_labels: Record<string, { events: number; days_with_alert: number; alert_days_per_100: number }>
  injection: { days_tested: number; healthy_days_available: number; window: string; alerts_before_injection_pct: Record<string, number>
    cases: Record<string, Record<string, { flagged_pct: number; median_delay_min: number | null }> & { reported_as_sensor_gap_pct?: number }> }
  labelled_outages: { start: string; end: string; basis: string; rules: Record<string, { detected: boolean; first_confirmed: string | null }> }[]
}
export interface ModelInfo {
  available: boolean; reason?: string; id?: number; sha256?: string; evaluation?: Evaluation | null
  info?: { split: Record<string, string>; features: string[]; seed: number; algorithm: string; exclusions: Record<string, Record<string, number>> }
}
export interface Trace {
  start: string; end: string; interval_minutes: number; values: Record<string, number | string | boolean | null>; source_meter: { start: string; kw: number; status: string; source_row: number }[]
  source_weather: Record<string, number | string | null>[]; scenario_changes: ScenarioChange[]; total_loss_pct: number; gamma_pdc: number; dc_kwp: number; ac_limit_kw: number; inverter_efficiency: number
  meter_snapshot: number; weather_snapshot: number
}
export interface Answer { intent: string; answer: string; method: string; suggestions: string[]; citations: { run_id: string; label: string; start?: string; end?: string }[] }
export interface Feeds { meter: Feed | null; weather: Feed | null; overlap: { start: string; end: string } | null; reason: string | null; inverter: { state: string; label: string; detail: string } }
export interface Refresh { outcome: 'refreshed' | 'using_cache' | 'no_cache'; stale: boolean; feed: Feed | null; error: { code: string; message: string } | null }
export interface LiveCheck { outcome: 'refreshed' | 'using_cache' | 'no_cache'; error: { message: string } | null
  data: { observed_start: string; observed_end: string; hours: number; retrieved_at: string; latest_ghi: number; peak_ghi: number; source: string; evidence_type: string; attribution: string; attribution_url: string } | null }
export interface Preview {
  total_rows: number; accepted: number; rejected: number; rejected_rows: { row: number; timestamp: string; value: string; reason: string }[]; notes: string[]; unit: string
  interval_minutes: number; start: string; end: string; energy_kwh: number; implausible: number; sample: { timestamp: string; kw: number; source_row: number; status: string }[]
}

export class ApiError extends Error {
  constructor(public code: string, message: string) { super(message) }
}

export async function api<T>(path: string, init?: { method?: string; body?: unknown; form?: FormData }): Promise<T> {
  let r: Response
  try {
    r = await fetch(`/api/v1${path}`, {
      method: init?.method ?? (init?.body || init?.form ? 'POST' : 'GET'),
      headers: { ...auth(), ...(init?.body ? { 'Content-Type': 'application/json' } : {}) },
      body: init?.form ?? (init?.body ? JSON.stringify(init.body) : undefined),
    })
  } catch {
    throw new ApiError('server_down', 'The SolarTrust server is not answering. Check that it is still running, then try again.')
  }
  const j = await r.json().catch(() => null)
  if (!r.ok) throw new ApiError(j?.error?.code ?? 'http_error', j?.error?.message ?? `The server answered with status ${r.status}.`)
  return j as T
}

export interface History {
  name: string; timezone: string; days: string[]; role: string[]; split: Record<string, string> | null; ac_limit_kw: number; minutes: number; slots: number; sunlight_top: number
  daily: Record<'measured_kwh' | 'physics_kwh' | 'ml_kwh' | 'sun_kwh_m2' | 'coverage_pct', (number | null)[]>; labels: { start: string; end: string; basis: string }[]
  model_reason: string | null; grid: Record<'measured' | 'physics' | 'sunlight', string>
}
export interface RuleRow { rule: string; min_run: number; loss_pct: number; events: number; alert_days_per_100: number; detected_pct: number; detected_ci: [number, number]; median_delay_min: number | null }
export interface ModelRow { model: string; detail: string; training_rows: number; n: number; mae_kw: number; rmse_kw: number; bias_kw: number; gain_vs_physics_kw: number; gain_ci: [number, number] }
export interface Experiment {
  id: string; plant_id: number; kind: 'rules' | 'models'; name: string; params: Record<string, unknown> & { period: 'explore' | 'confirm' }; status: string; progress: number; stage: string; error: { message: string } | null
  code_version: string; created_at: string; finished_at: string | null; confirm_looks: number | null; inputs?: { split: Record<string, string>; meter_sha256: string; weather_sha256: string }
  result?: { rows: (RuleRow | ModelRow)[]; days_tested?: number; healthy_days?: number; daylight_days?: number; test_intervals?: number; test_days?: number; bootstrap?: string } | null
}
export interface LoggedEvent extends ReviewEvent { label: string | null; note: string; source: string | null }
export interface EventLog { timezone: string; period: [string, string]; choices: Record<string, string>; events: LoggedEvent[]; labelled: number; false_alarms: number; false_alarm_share_pct: number | null; false_alarm_ci: [number, number] | null }

// Platform endpoints return documented JSON (see /api/v1/docs). Pages read it through this alias.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type J = any
let token = ''
try { token = sessionStorage.getItem('solartrust-token') ?? '' } catch { /* no storage */ }
export const setToken = (t: string) => { token = t; try { sessionStorage.setItem('solartrust-token', t) } catch { /* no storage */ } }
export const auth = (): Record<string, string> => token ? { Authorization: `Bearer ${token}` } : {}
export const qs = (o: Record<string, string | number | null | undefined>) => { const q = new URLSearchParams(); for (const [k, v] of Object.entries(o)) if (v != null && v !== '') q.set(k, String(v)); return q.size ? `?${q}` : '' }
