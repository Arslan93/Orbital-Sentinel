export type ObjectKind = "protected" | "debris" | "hazardous";

export type SpaceObject = {
  object_id: string;
  name: string;
  kind: ObjectKind;
};

export type StateVector = {
  position_km: [number, number, number];
  velocity_km_s: [number, number, number];
};

export type Observation = {
  object_id: string;
  sample_id: number;
  observed_at_utc: string;
  measured_state: StateVector;
  position_sigma_km: number;
  velocity_sigma_km_s: number;
  brightness: BrightnessEvidence | null;
};

export type BrightnessEvidence = {
  signal: number;
  signal_sigma: number;
  measured_range_km: number;
  range_sigma_km: number;
};

export type SizeEstimate = {
  object_id: string;
  diameter_min_m: number;
  diameter_max_m: number;
  interval_width_m: number;
  evidence_count: number;
  last_observed_at_utc: string | null;
  data_age_sim_s: number | null;
  stale: boolean;
  reflectivity_min: number;
  reflectivity_max: number;
  signal_sigma_multiplier: number;
  range_sigma_multiplier: number;
  optical_scale: number;
};

export type Scenario = {
  scenario_id: string;
  name: string;
  seed: number;
  epoch_utc: string;
  objects: SpaceObject[];
};

export type SimulationClock = {
  scenario_time_utc: string;
  elapsed_sim_seconds: number;
  speed: number;
  running: boolean;
};

export type ScenarioSnapshot = {
  scenario: Scenario;
  clock: SimulationClock;
  observations: Observation[];
  link: LinkStatus;
  tracks: TrackSummary[];
  active_conjunctions: ConjunctionSummary[];
  size_estimates: SizeEstimate[];
};

export type RiskBand = "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";
export type ConjunctionState = "OPEN" | "MONITORING" | "ACKNOWLEDGED" | "CLEARED" | "PASSED";
export type ConjunctionSummary = {
  event_id: string;
  protected_id: string;
  debris_id: string;
  band: RiskBand;
  state: ConjunctionState;
  first_detected_at_utc: string;
  tca_utc: string;
  seconds_to_tca: number;
  first_detection_lead_time_sim_s: number;
  miss_distance_km: number;
  relative_speed_km_s: number;
  combined_position_sigma_km: number;
  guarded_miss_distance_km: number;
  normalized_miss_distance: number;
  max_track_age_sim_s: number;
  stale: boolean;
  revision_count: number;
};

export type ConjunctionConfig = {
  horizon_sim_s: number;
  coarse_step_sim_s: number;
  screen_distance_km: number;
  medium_guarded_miss_km: number;
  high_guarded_miss_km: number;
  critical_guarded_miss_km: number;
  uncertainty_sigma_multiplier: number;
  max_uncertainty_allowance_km: number;
  forecast_acceleration_sigma_km_s2: number;
  high_lead_sim_s: number;
  critical_lead_sim_s: number;
  pass_grace_sim_s: number;
};
export type DistancePoint = { offset_sim_s: number; distance_km: number };
export type ConjunctionDetail = {
  summary: ConjunctionSummary;
  config: ConjunctionConfig;
  size_estimate: SizeEstimate | null;
  evidence: {
    protected_status: TrackStatus;
    debris_status: TrackStatus;
    protected_position_km: [number, number, number];
    debris_position_km: [number, number, number];
    protected_velocity_km_s: [number, number, number];
    debris_velocity_km_s: [number, number, number];
    protected_tca_position_km: [number, number, number];
    debris_tca_position_km: [number, number, number];
    relative_position_km: [number, number, number];
    relative_velocity_km_s: [number, number, number];
    combined_position_covariance_km2: number[][];
    coarse_min_distance_km: number;
    reasons: string[];
    distance_curve: DistancePoint[];
  };
};
export type ConjunctionHistoryEntry = {
  revision: number;
  at_utc: string;
  kind: string;
  state: ConjunctionState;
  band: RiskBand;
  reason: string;
  miss_distance_km: number;
  guarded_miss_distance_km: number;
};
export type ConjunctionHistory = { event_id: string; entries: ConjunctionHistoryEntry[] };
export type ConjunctionEvaluation = {
  event_id: string;
  predicted_tca_utc: string;
  truth_minimum_at_utc: string;
  truth_minimum_at_horizon_boundary: boolean;
  tca_error_sim_s: number | null;
  predicted_miss_distance_km: number;
  truth_minimum_distance_km: number;
  miss_distance_error_km: number | null;
  predicted_detection_lead_time_sim_s: number;
  truth_detection_lead_time_sim_s: number | null;
};

export type MissionEvidence = {
  scenario_time_utc: string;
  tracking: { total_tracks: number; confirmed: number; coasting: number; lost: number; accepted: number; rejected: number };
  communication: {
    delay_count: number;
    delay_mean_ms: number | null;
    delay_p50_ms: number | null;
    delay_p95_ms: number | null;
    transport_p50_ms: number | null;
    transport_p95_ms: number | null;
    recovery_age_p50_ms: number | null;
    recovery_age_p95_ms: number | null;
    last_outage_duration_s: number | null;
    peak_queue_depth: number;
    last_recovery_duration_s: number | null;
    delivered: number;
    dropped: number;
    duplicates: number;
  };
  sizes: { estimates: SizeEstimate[] };
  conjunctions: { total_events: number; active_events: number; low: number; medium: number; high: number; critical: number };
  uncertainty_history: { object_id: string; observed_at_utc: string; position_sigma_km: number }[];
  evaluation?: EvaluationSnapshot;
};

export type TrackStatus = "TENTATIVE" | "CONFIRMED" | "COASTING" | "LOST";
export type TrackSummary = {
  object_id: string;
  status: TrackStatus;
  estimated_at_utc: string;
  last_observed_at_utc: string;
  estimated_state: StateVector;
  covariance: number[][];
  position_sigma_km: number;
  velocity_sigma_km_s: number;
  data_age_sim_s: number;
  accepted_count: number;
  rejected_count: number;
  residual_position_km: number | null;
  residual_velocity_km_s: number | null;
  last_nis: number | null;
};

export type EvaluationOverlay = {
  object_id: string;
  measured_at_utc: string;
  truth_at_utc: string;
  measurement_position_km: [number, number, number];
  truth_position_km: [number, number, number];
};
export type EvaluationSnapshot = {
  metrics: {
    sample_count: number;
    raw_position_rmse_km: number | null;
    filtered_position_rmse_km: number | null;
  };
  overlays: EvaluationOverlay[];
  conjunctions: { events: ConjunctionEvaluation[] };
  sizes: {
    entries: { object_id: string; true_diameter_m: number; true_reflectivity: number; covered: boolean; interval_width_m: number; evidence_count: number }[];
    coverage_fraction: number | null;
    mean_interval_width_m: number | null;
  } | null;
};

export type ScenarioAction = "start" | "pause" | "reset";
export type LinkMode = "normal" | "degraded" | "outage" | "recovery";
export type LinkState = "UP" | "DEGRADED" | "DOWN" | "RECOVERING";

export type LinkConfig = {
  latency_ms: number;
  jitter_ms: number;
  packet_loss_rate: number;
  duplicate_rate: number;
  recovery_rate_per_s: number;
  max_queue_size: number;
};

export type LinkStatus = {
  state: LinkState;
  config: LinkConfig;
  queue_depth: number;
  in_flight: number;
  last_contact_utc: string | null;
  data_age_sim_s: number | null;
  last_latency_ms: number | null;
  generated: number;
  delivered: number;
  dropped: number;
  duplicates: number;
  invalid: number;
};

export type CommunicationEvent = {
  event_id: number;
  at_utc: string;
  kind: string;
  message: string;
  sequence_number: number | null;
  observationId: string | null;
};

const apiBase = (process.env.NEXT_PUBLIC_API_BASE_URL ?? process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

export async function getScenario(signal: AbortSignal): Promise<ScenarioSnapshot> {
  return requestScenario("GET", "/api/scenario", signal);
}

export async function controlScenario(
  action: ScenarioAction,
  signal: AbortSignal,
  stopAtSimS?: number,
): Promise<ScenarioSnapshot> {
  const suffix = stopAtSimS === undefined ? "" : `?stop_at_sim_s=${stopAtSimS}`;
  return requestScenario("POST", `/api/scenario/${action}${suffix}`, signal);
}

export async function controlLink(mode: LinkMode, signal: AbortSignal): Promise<ScenarioSnapshot> {
  return requestScenario("POST", "/api/link/control", signal, { mode });
}

export async function getLinkEvents(signal: AbortSignal): Promise<CommunicationEvent[]> {
  const response = await fetch(`${apiBase}/api/link/events`, { cache: "no-store", signal });
  if (!response.ok) throw new Error(`Link events API returned ${response.status}`);
  const body: unknown = await response.json();
  if (!isRecord(body) || !Array.isArray(body.events) || !body.events.every(isCommunicationEvent)) {
    throw new Error("Invalid communication events response");
  }
  return body.events;
}

export async function getEvaluation(signal: AbortSignal): Promise<EvaluationSnapshot> {
  const response = await fetch(`${apiBase}/api/evaluation`, { cache: "no-store", signal });
  if (!response.ok) throw new Error(`Evaluation API returned ${response.status}`);
  const body: unknown = await response.json();
  if (!isRecord(body) || !isRecord(body.metrics) || !Array.isArray(body.overlays) ||
      !body.overlays.every((item) => isRecord(item) && typeof item.object_id === "string" &&
        isVector3(item.measurement_position_km) && isVector3(item.truth_position_km) &&
        typeof item.measured_at_utc === "string" && typeof item.truth_at_utc === "string") ||
      !isRecord(body.conjunctions) || !Array.isArray(body.conjunctions.events) ||
      !body.conjunctions.events.every((item) => isRecord(item) &&
        typeof item.event_id === "string" &&
        typeof item.truth_minimum_at_horizon_boundary === "boolean" &&
        typeof item.predicted_detection_lead_time_sim_s === "number") ||
      typeof body.metrics.sample_count !== "number" ||
      !(body.metrics.raw_position_rmse_km === null || typeof body.metrics.raw_position_rmse_km === "number") ||
      !(body.metrics.filtered_position_rmse_km === null || typeof body.metrics.filtered_position_rmse_km === "number")) {
    throw new Error("Invalid evaluation response");
  }
  return body as EvaluationSnapshot;
}

export async function getMissionEvidence(includeEvaluation: boolean, signal: AbortSignal): Promise<MissionEvidence> {
  const response = await fetch(`${apiBase}/api/mission/evidence${includeEvaluation ? "?include_evaluation=true" : ""}`, { cache: "no-store", signal });
  if (!response.ok) throw new Error(`Mission evidence returned ${response.status}`);
  const body: unknown = await response.json();
  if (!isRecord(body) || !isRecord(body.tracking) || !isRecord(body.communication) ||
      !isRecord(body.sizes) || !Array.isArray(body.sizes.estimates) ||
      !body.sizes.estimates.every(isSizeEstimate) || !isRecord(body.conjunctions) ||
      !Array.isArray(body.uncertainty_history)) throw new Error("Invalid mission evidence");
  return body as MissionEvidence;
}

export function exportUrl(path: string, includeEvaluation: boolean): string {
  return `${apiBase}${path}${includeEvaluation ? "?include_evaluation=true" : ""}`;
}

export async function getConjunctionDetail(eventId: string, signal: AbortSignal): Promise<ConjunctionDetail> {
  const response = await fetch(`${apiBase}/api/conjunctions/${encodeURIComponent(eventId)}`, { cache: "no-store", signal });
  if (!response.ok) throw new Error(`Conjunction detail returned ${response.status}`);
  const body: unknown = await response.json();
  if (!isConjunctionDetail(body)) throw new Error("Invalid conjunction detail");
  return body;
}

export async function getConjunctions(signal: AbortSignal): Promise<ConjunctionSummary[]> {
  const response = await fetch(`${apiBase}/api/conjunctions`, { cache: "no-store", signal });
  if (!response.ok) throw new Error(`Conjunction list returned ${response.status}`);
  const body: unknown = await response.json();
  if (!isRecord(body) || !Array.isArray(body.events) || !body.events.every(isConjunctionSummary)) {
    throw new Error("Invalid conjunction list");
  }
  return body.events;
}

export async function getConjunctionHistory(eventId: string, signal: AbortSignal): Promise<ConjunctionHistory> {
  const response = await fetch(`${apiBase}/api/conjunctions/${encodeURIComponent(eventId)}/history`, { cache: "no-store", signal });
  if (!response.ok) throw new Error(`Conjunction history returned ${response.status}`);
  const body: unknown = await response.json();
  if (!isRecord(body) || body.event_id !== eventId || !Array.isArray(body.entries) || !body.entries.every((entry) =>
    isRecord(entry) && typeof entry.revision === "number" && typeof entry.at_utc === "string" &&
    typeof entry.kind === "string" && ["OPEN", "MONITORING", "ACKNOWLEDGED", "CLEARED", "PASSED"].includes(String(entry.state)) &&
    ["LOW", "MEDIUM", "HIGH", "CRITICAL"].includes(String(entry.band)) && typeof entry.reason === "string" &&
    typeof entry.miss_distance_km === "number" && typeof entry.guarded_miss_distance_km === "number"
  )) throw new Error("Invalid conjunction history");
  return body as ConjunctionHistory;
}

export async function getConjunctionConfig(signal: AbortSignal): Promise<ConjunctionConfig> {
  const response = await fetch(`${apiBase}/api/conjunctions/config`, { cache: "no-store", signal });
  if (!response.ok) throw new Error(`Conjunction config returned ${response.status}`);
  const body: unknown = await response.json();
  if (!isConjunctionConfig(body)) throw new Error("Invalid conjunction config");
  return body;
}

export async function acknowledgeConjunction(eventId: string, signal: AbortSignal): Promise<ConjunctionDetail> {
  const response = await fetch(`/api/control/conjunctions/${encodeURIComponent(eventId)}/ack`, {
    method: "POST", cache: "no-store", signal,
  });
  if (!response.ok) throw new Error(`Conjunction acknowledgement returned ${response.status}`);
  const body: unknown = await response.json();
  if (!isConjunctionDetail(body)) throw new Error("Invalid acknowledgement response");
  return body;
}

async function requestScenario(
  method: "GET" | "POST",
  path: string,
  signal: AbortSignal,
  payload?: Record<string, string>,
) {
  const url = method === "GET" ? `${apiBase}${path}` : `/api/control${path.replace(/^\/api/, "")}`;
  const response = await fetch(url, {
    method,
    cache: "no-store",
    signal,
    headers: payload ? { "Content-Type": "application/json" } : undefined,
    body: payload ? JSON.stringify(payload) : undefined,
  });
  if (!response.ok) throw new Error(`Scenario API returned ${response.status}`);
  const body: unknown = await response.json();
  if (!isScenarioSnapshot(body)) throw new Error("Invalid scenario snapshot");
  return body;
}

function isCommunicationEvent(value: unknown): value is CommunicationEvent {
  if (!isRecord(value)) return false;
  return (
    typeof value.event_id === "number" &&
    typeof value.at_utc === "string" &&
    typeof value.kind === "string" &&
    typeof value.message === "string" &&
    (value.sequence_number === null || typeof value.sequence_number === "number") &&
    (value.observationId === null || typeof value.observationId === "string")
  );
}

function isLinkStatus(value: unknown): value is LinkStatus {
  if (!isRecord(value) || !isRecord(value.config)) return false;
  return (
    ["UP", "DEGRADED", "DOWN", "RECOVERING"].includes(String(value.state)) &&
    typeof value.queue_depth === "number" &&
    typeof value.in_flight === "number" &&
    (value.last_contact_utc === null || typeof value.last_contact_utc === "string") &&
    (value.data_age_sim_s === null || typeof value.data_age_sim_s === "number") &&
    (value.last_latency_ms === null || typeof value.last_latency_ms === "number") &&
    typeof value.generated === "number" &&
    typeof value.delivered === "number" &&
    typeof value.dropped === "number" &&
    typeof value.duplicates === "number" &&
    typeof value.invalid === "number" &&
    typeof value.config.latency_ms === "number" &&
    typeof value.config.jitter_ms === "number" &&
    typeof value.config.packet_loss_rate === "number" &&
    typeof value.config.duplicate_rate === "number" &&
    typeof value.config.recovery_rate_per_s === "number" &&
    typeof value.config.max_queue_size === "number"
  );
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function isVector3(value: unknown): value is [number, number, number] {
  return Array.isArray(value) && value.length === 3 && value.every(
    (axis) => typeof axis === "number" && Number.isFinite(axis),
  );
}

function isObservation(value: unknown): value is Observation {
  if (!isRecord(value) || !isRecord(value.measured_state)) return false;
  return (
    typeof value.object_id === "string" &&
    typeof value.sample_id === "number" &&
    typeof value.observed_at_utc === "string" &&
    isVector3(value.measured_state.position_km) &&
    isVector3(value.measured_state.velocity_km_s) &&
    typeof value.position_sigma_km === "number" &&
    typeof value.velocity_sigma_km_s === "number" &&
    (value.brightness === null || (isRecord(value.brightness) &&
      ["signal", "signal_sigma", "measured_range_km", "range_sigma_km"].every(
        (key) => typeof (value.brightness as Record<string, unknown>)[key] === "number"
      )))
  );
}

function isSizeEstimate(value: unknown): value is SizeEstimate {
  return isRecord(value) && typeof value.object_id === "string" &&
    ["diameter_min_m", "diameter_max_m", "interval_width_m", "evidence_count",
      "reflectivity_min", "reflectivity_max", "optical_scale"].every(
      (key) => typeof value[key] === "number" && Number.isFinite(value[key] as number)) &&
    typeof value.stale === "boolean";
}

function isTrack(value: unknown): value is TrackSummary {
  if (!isRecord(value) || !isRecord(value.estimated_state) || !Array.isArray(value.covariance)) return false;
  return (
    typeof value.object_id === "string" &&
    ["TENTATIVE", "CONFIRMED", "COASTING", "LOST"].includes(String(value.status)) &&
    typeof value.estimated_at_utc === "string" &&
    typeof value.last_observed_at_utc === "string" &&
    isVector3(value.estimated_state.position_km) &&
    isVector3(value.estimated_state.velocity_km_s) &&
    value.covariance.length === 6 &&
    value.covariance.every((row) => Array.isArray(row) && row.length === 6 &&
      row.every((entry) => typeof entry === "number" && Number.isFinite(entry))) &&
    typeof value.position_sigma_km === "number" &&
    typeof value.velocity_sigma_km_s === "number" &&
    typeof value.data_age_sim_s === "number" &&
    typeof value.accepted_count === "number" &&
    typeof value.rejected_count === "number" &&
    (value.residual_position_km === null || typeof value.residual_position_km === "number") &&
    (value.residual_velocity_km_s === null || typeof value.residual_velocity_km_s === "number") &&
    (value.last_nis === null || typeof value.last_nis === "number")
  );
}

function isConjunctionSummary(value: unknown): value is ConjunctionSummary {
  if (!isRecord(value)) return false;
  return (
    typeof value.event_id === "string" &&
    typeof value.protected_id === "string" &&
    typeof value.debris_id === "string" &&
    ["LOW", "MEDIUM", "HIGH", "CRITICAL"].includes(String(value.band)) &&
    ["OPEN", "MONITORING", "ACKNOWLEDGED", "CLEARED", "PASSED"].includes(String(value.state)) &&
    typeof value.first_detected_at_utc === "string" &&
    typeof value.tca_utc === "string" &&
    ["seconds_to_tca", "first_detection_lead_time_sim_s", "miss_distance_km",
      "relative_speed_km_s", "combined_position_sigma_km", "guarded_miss_distance_km",
      "normalized_miss_distance", "max_track_age_sim_s", "revision_count"].every(
      (key) => typeof value[key] === "number" && Number.isFinite(value[key] as number)
    ) &&
    typeof value.stale === "boolean"
  );
}

function isConjunctionConfig(value: unknown): value is ConjunctionConfig {
  if (!isRecord(value)) return false;
  return [
    "horizon_sim_s", "coarse_step_sim_s", "screen_distance_km", "medium_guarded_miss_km",
    "high_guarded_miss_km", "critical_guarded_miss_km", "uncertainty_sigma_multiplier",
    "max_uncertainty_allowance_km", "forecast_acceleration_sigma_km_s2",
    "high_lead_sim_s", "critical_lead_sim_s", "pass_grace_sim_s",
  ].every((key) => typeof value[key] === "number" && Number.isFinite(value[key] as number));
}

function isConjunctionDetail(value: unknown): value is ConjunctionDetail {
  if (!isRecord(value) || !isConjunctionSummary(value.summary) ||
      !isConjunctionConfig(value.config) || !isRecord(value.evidence) ||
      !(value.size_estimate === null || isSizeEstimate(value.size_estimate))) return false;
  const evidence = value.evidence;
  return (
    isVector3(evidence.protected_position_km) && isVector3(evidence.debris_position_km) &&
    isVector3(evidence.protected_velocity_km_s) && isVector3(evidence.debris_velocity_km_s) &&
    isVector3(evidence.protected_tca_position_km) && isVector3(evidence.debris_tca_position_km) &&
    isVector3(evidence.relative_position_km) && isVector3(evidence.relative_velocity_km_s) &&
    Array.isArray(evidence.distance_curve) &&
    evidence.distance_curve.every((point) => isRecord(point) &&
      typeof point.offset_sim_s === "number" && typeof point.distance_km === "number") &&
    Array.isArray(evidence.reasons) && evidence.reasons.every((reason) => typeof reason === "string")
  );
}

function isScenarioSnapshot(value: unknown): value is ScenarioSnapshot {
  if (!isRecord(value) || !isRecord(value.scenario) || !isRecord(value.clock)) return false;
  const { scenario, clock, observations, tracks, active_conjunctions, size_estimates } = value;
  if (!Array.isArray(scenario.objects) || !Array.isArray(observations) ||
      !Array.isArray(tracks) || !Array.isArray(active_conjunctions) ||
      !Array.isArray(size_estimates)) return false;
  return (
    scenario.scenario_id === "silent-shard" &&
    typeof scenario.name === "string" &&
    typeof scenario.seed === "number" &&
    typeof scenario.epoch_utc === "string" &&
    [10, 50].includes(scenario.objects.length) &&
    scenario.objects.every((item) => isRecord(item) &&
      typeof item.object_id === "string" &&
      typeof item.name === "string" &&
      ["protected", "debris", "hazardous"].includes(String(item.kind))) &&
    typeof clock.scenario_time_utc === "string" &&
    typeof clock.elapsed_sim_seconds === "number" &&
    typeof clock.speed === "number" &&
    typeof clock.running === "boolean" &&
    observations.length <= scenario.objects.length && observations.every(isObservation) &&
    tracks.length <= scenario.objects.length && tracks.every(isTrack) &&
    active_conjunctions.every(isConjunctionSummary) &&
    size_estimates.every(isSizeEstimate) &&
    isLinkStatus(value.link)
  );
}
