"""Typed public contracts. Scenario metadata never contains orbit truth."""

from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator


def _utc_only(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() != timedelta(0):
        raise ValueError("timestamp must be UTC and timezone-aware")
    return value.astimezone(timezone.utc)


UtcTimestamp = Annotated[datetime, AfterValidator(_utc_only)]
Vector3 = tuple[float, float, float]


class ObjectKind(str, Enum):
    PROTECTED = "protected"
    DEBRIS = "debris"
    HAZARDOUS = "hazardous"


class FrozenModel(BaseModel):
    model_config = ConfigDict(frozen=True, populate_by_name=True, extra="forbid")


class SpaceObject(FrozenModel):
    object_id: str
    name: str
    kind: ObjectKind


class StateVector(FrozenModel):
    position_km: Vector3
    velocity_km_s: Vector3


class BrightnessEvidence(FrozenModel):
    """Delivered normalized optical signal and measured range; never truth."""

    signal: float = Field(ge=0, allow_inf_nan=False)
    signal_sigma: float = Field(gt=0, allow_inf_nan=False)
    measured_range_km: float = Field(gt=0, allow_inf_nan=False)
    range_sigma_km: float = Field(gt=0, allow_inf_nan=False)


class Observation(FrozenModel):
    object_id: str
    sample_id: int = Field(ge=1)
    observed_at_utc: UtcTimestamp
    measured_state: StateVector
    position_sigma_km: float = Field(gt=0)
    velocity_sigma_km_s: float = Field(gt=0)
    brightness: BrightnessEvidence | None = None


class Scenario(FrozenModel):
    scenario_id: str
    name: str
    seed: int
    epoch_utc: UtcTimestamp
    objects: tuple[SpaceObject, ...]


class SimulationClock(FrozenModel):
    scenario_time_utc: UtcTimestamp
    elapsed_sim_seconds: float = Field(ge=0)
    speed: float = Field(gt=0)
    running: bool


class GeneratedSnapshot(FrozenModel):
    """Simulator output for the onboard pipeline, never an API response."""

    scenario: Scenario
    clock: SimulationClock
    observations: tuple[Observation, ...]


class ObservationEnvelope(FrozenModel):
    observation_id: str = Field(alias="observationId", min_length=1)
    sequence_number: int = Field(alias="sequenceNumber", ge=1)
    observation: Observation


class LinkState(str, Enum):
    UP = "UP"
    DEGRADED = "DEGRADED"
    DOWN = "DOWN"
    RECOVERING = "RECOVERING"


class LinkMode(str, Enum):
    NORMAL = "normal"
    DEGRADED = "degraded"
    OUTAGE = "outage"
    RECOVERY = "recovery"


class LinkConfig(FrozenModel):
    latency_ms: float = Field(default=0, ge=0, le=60_000)
    jitter_ms: float = Field(default=0, ge=0, le=60_000)
    packet_loss_rate: float = Field(default=0, ge=0, le=1)
    duplicate_rate: float = Field(default=0, ge=0, le=1)
    recovery_rate_per_s: float = Field(default=20, gt=0, le=1000)
    max_queue_size: int = Field(default=500, ge=1, le=100_000)


class LinkStatus(FrozenModel):
    state: LinkState
    config: LinkConfig
    queue_depth: int = Field(ge=0)
    in_flight: int = Field(ge=0)
    last_contact_utc: UtcTimestamp | None
    data_age_sim_s: float | None = Field(ge=0)
    last_latency_ms: float | None = Field(ge=0)
    generated: int = Field(ge=0)
    delivered: int = Field(ge=0)
    dropped: int = Field(ge=0)
    duplicates: int = Field(ge=0)
    invalid: int = Field(ge=0)


class CommunicationEvent(FrozenModel):
    event_id: int = Field(ge=1)
    at_utc: UtcTimestamp
    kind: str
    message: str
    sequence_number: int | None = None
    observation_id: str | None = Field(default=None, serialization_alias="observationId")


class CommunicationEventList(FrozenModel):
    events: tuple[CommunicationEvent, ...]


class LinkControlRequest(FrozenModel):
    mode: LinkMode


class TrackLifecycle(str, Enum):
    TENTATIVE = "TENTATIVE"
    CONFIRMED = "CONFIRMED"
    COASTING = "COASTING"
    LOST = "LOST"


Covariance6 = tuple[
    tuple[float, float, float, float, float, float],
    tuple[float, float, float, float, float, float],
    tuple[float, float, float, float, float, float],
    tuple[float, float, float, float, float, float],
    tuple[float, float, float, float, float, float],
    tuple[float, float, float, float, float, float],
]


class TrackSummary(FrozenModel):
    object_id: str
    status: TrackLifecycle
    estimated_at_utc: UtcTimestamp
    last_observed_at_utc: UtcTimestamp
    estimated_state: StateVector
    covariance: Covariance6
    position_sigma_km: float = Field(ge=0)
    velocity_sigma_km_s: float = Field(ge=0)
    data_age_sim_s: float = Field(ge=0)
    accepted_count: int = Field(ge=0)
    rejected_count: int = Field(ge=0)
    residual_position_km: float | None = Field(default=None, ge=0)
    residual_velocity_km_s: float | None = Field(default=None, ge=0)
    last_nis: float | None = Field(default=None, ge=0)


class TrackHistoryEntry(FrozenModel):
    observation_id: str
    sequence_number: int = Field(ge=1)
    observed_at_utc: UtcTimestamp
    measurement_position_km: Vector3
    estimated_state: StateVector
    position_sigma_km: float = Field(ge=0)
    residual_position_km: float = Field(ge=0)
    nis: float | None = Field(default=None, ge=0)


class TrackHistory(FrozenModel):
    object_id: str
    entries: tuple[TrackHistoryEntry, ...]


class TrackRejection(FrozenModel):
    object_id: str
    observation_id: str
    sequence_number: int = Field(ge=1)
    observed_at_utc: UtcTimestamp
    reason: str
    nis: float | None = Field(default=None, ge=0)


class TrackRejectionList(FrozenModel):
    object_id: str
    rejections: tuple[TrackRejection, ...]


class TrackMetrics(FrozenModel):
    total_tracks: int = Field(ge=0)
    tentative: int = Field(ge=0)
    confirmed: int = Field(ge=0)
    coasting: int = Field(ge=0)
    lost: int = Field(ge=0)
    accepted: int = Field(ge=0)
    rejected: int = Field(ge=0)


class EvaluationOverlay(FrozenModel):
    object_id: str
    measured_at_utc: UtcTimestamp
    truth_at_utc: UtcTimestamp
    measurement_position_km: Vector3
    truth_position_km: Vector3


class EvaluationMetrics(FrozenModel):
    sample_count: int = Field(ge=0)
    raw_position_rmse_km: float | None = Field(default=None, ge=0)
    filtered_position_rmse_km: float | None = Field(default=None, ge=0)


class RiskBand(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class ConjunctionState(str, Enum):
    OPEN = "OPEN"
    MONITORING = "MONITORING"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    CLEARED = "CLEARED"
    PASSED = "PASSED"


class ConjunctionConfig(FrozenModel):
    horizon_sim_s: float = Field(default=900, gt=0, le=86_400)
    coarse_step_sim_s: float = Field(default=30, gt=0, le=3_600)
    screen_distance_km: float = Field(default=30, gt=0)
    medium_guarded_miss_km: float = Field(default=20, gt=0)
    high_guarded_miss_km: float = Field(default=15, gt=0)
    critical_guarded_miss_km: float = Field(default=5, gt=0)
    uncertainty_sigma_multiplier: float = Field(default=2, ge=0, le=10)
    max_uncertainty_allowance_km: float = Field(default=2, ge=0)
    forecast_acceleration_sigma_km_s2: float = Field(default=0.00001, gt=0)
    high_lead_sim_s: float = Field(default=330, gt=0)
    critical_lead_sim_s: float = Field(default=120, gt=0)
    pass_grace_sim_s: float = Field(default=120, ge=0)

    @model_validator(mode="after")
    def validate_thresholds(self):
        if not (
            self.critical_guarded_miss_km
            < self.high_guarded_miss_km
            < self.medium_guarded_miss_km
            < self.screen_distance_km
        ):
            raise ValueError("risk thresholds must increase from CRITICAL to screen distance")
        if self.coarse_step_sim_s > self.horizon_sim_s:
            raise ValueError("coarse step must not exceed horizon")
        if self.critical_lead_sim_s >= self.high_lead_sim_s:
            raise ValueError("critical lead must be shorter than high lead")
        return self


Matrix3 = tuple[
    tuple[float, float, float],
    tuple[float, float, float],
    tuple[float, float, float],
]


class DistancePoint(FrozenModel):
    offset_sim_s: float = Field(ge=0)
    distance_km: float = Field(ge=0)


class ConjunctionSummary(FrozenModel):
    event_id: str
    protected_id: str
    debris_id: str
    band: RiskBand
    state: ConjunctionState
    first_detected_at_utc: UtcTimestamp
    tca_utc: UtcTimestamp
    seconds_to_tca: float = Field(ge=0)
    first_detection_lead_time_sim_s: float = Field(ge=0)
    miss_distance_km: float = Field(ge=0)
    relative_speed_km_s: float = Field(ge=0)
    combined_position_sigma_km: float = Field(ge=0)
    guarded_miss_distance_km: float = Field(ge=0)
    normalized_miss_distance: float = Field(ge=0)
    max_track_age_sim_s: float = Field(ge=0)
    stale: bool
    revision_count: int = Field(ge=1)


class ConjunctionEvidence(FrozenModel):
    protected_status: TrackLifecycle
    debris_status: TrackLifecycle
    protected_position_km: Vector3
    debris_position_km: Vector3
    protected_velocity_km_s: Vector3
    debris_velocity_km_s: Vector3
    protected_tca_position_km: Vector3
    debris_tca_position_km: Vector3
    relative_position_km: Vector3
    relative_velocity_km_s: Vector3
    combined_position_covariance_km2: Matrix3
    coarse_min_distance_km: float = Field(ge=0)
    reasons: tuple[str, ...]
    distance_curve: tuple[DistancePoint, ...]


class ConjunctionDetail(FrozenModel):
    summary: ConjunctionSummary
    evidence: ConjunctionEvidence
    config: ConjunctionConfig
    size_estimate: "SizeEstimate | None" = None


class ConjunctionList(FrozenModel):
    events: tuple[ConjunctionSummary, ...]


class ConjunctionHistoryEntry(FrozenModel):
    revision: int = Field(ge=1)
    at_utc: UtcTimestamp
    kind: str
    state: ConjunctionState
    band: RiskBand
    reason: str
    miss_distance_km: float = Field(ge=0)
    guarded_miss_distance_km: float = Field(ge=0)


class ConjunctionHistory(FrozenModel):
    event_id: str
    entries: tuple[ConjunctionHistoryEntry, ...]


class ConjunctionMetrics(FrozenModel):
    total_events: int = Field(ge=0)
    active_events: int = Field(ge=0)
    low: int = Field(ge=0)
    medium: int = Field(ge=0)
    high: int = Field(ge=0)
    critical: int = Field(ge=0)
    acknowledged: int = Field(ge=0)
    cleared: int = Field(ge=0)
    passed: int = Field(ge=0)


class ConjunctionEvaluation(FrozenModel):
    event_id: str
    predicted_tca_utc: UtcTimestamp
    truth_minimum_at_utc: UtcTimestamp
    truth_minimum_at_horizon_boundary: bool
    tca_error_sim_s: float | None = Field(default=None, ge=0)
    predicted_miss_distance_km: float = Field(ge=0)
    truth_minimum_distance_km: float = Field(ge=0)
    miss_distance_error_km: float | None = Field(default=None, ge=0)
    predicted_detection_lead_time_sim_s: float = Field(ge=0)
    truth_detection_lead_time_sim_s: float | None = Field(default=None, ge=0)


class ConjunctionEvaluationList(FrozenModel):
    events: tuple[ConjunctionEvaluation, ...]


class EvaluationSnapshot(FrozenModel):
    metrics: EvaluationMetrics
    overlays: tuple[EvaluationOverlay, ...]
    conjunctions: ConjunctionEvaluationList = ConjunctionEvaluationList(events=())
    sizes: "SizeEvaluation | None" = None


class SizeEstimate(FrozenModel):
    object_id: str
    diameter_min_m: float = Field(ge=0)
    diameter_max_m: float = Field(ge=0)
    interval_width_m: float = Field(ge=0)
    evidence_count: int = Field(ge=0)
    last_observed_at_utc: UtcTimestamp | None = None
    data_age_sim_s: float | None = Field(default=None, ge=0)
    stale: bool
    reflectivity_min: float = Field(gt=0)
    reflectivity_max: float = Field(gt=0)
    signal_sigma_multiplier: float = Field(gt=0)
    range_sigma_multiplier: float = Field(gt=0)
    optical_scale: float = Field(gt=0)


class SizeEstimateList(FrozenModel):
    estimates: tuple[SizeEstimate, ...]


class SizeEvaluationEntry(FrozenModel):
    object_id: str
    true_diameter_m: float = Field(gt=0)
    true_reflectivity: float = Field(gt=0)
    covered: bool
    interval_width_m: float = Field(ge=0)
    evidence_count: int = Field(ge=0)


class SizeEvaluation(FrozenModel):
    entries: tuple[SizeEvaluationEntry, ...] = ()
    coverage_fraction: float | None = Field(default=None, ge=0, le=1)
    mean_interval_width_m: float | None = Field(default=None, ge=0)


class CommunicationMetrics(FrozenModel):
    delay_count: int = Field(ge=0)
    delay_mean_ms: float | None = Field(default=None, ge=0)
    delay_p50_ms: float | None = Field(default=None, ge=0)
    delay_p95_ms: float | None = Field(default=None, ge=0)
    transport_p50_ms: float | None = Field(default=None, ge=0)
    transport_p95_ms: float | None = Field(default=None, ge=0)
    recovery_age_p50_ms: float | None = Field(default=None, ge=0)
    recovery_age_p95_ms: float | None = Field(default=None, ge=0)
    last_outage_duration_s: float | None = Field(default=None, ge=0)
    peak_queue_depth: int = Field(ge=0)
    last_recovery_duration_s: float | None = Field(default=None, ge=0)
    delivered: int = Field(ge=0)
    dropped: int = Field(ge=0)
    duplicates: int = Field(ge=0)


class UncertaintyPoint(FrozenModel):
    object_id: str
    observed_at_utc: UtcTimestamp
    position_sigma_km: float = Field(ge=0)


class MissionEvidence(FrozenModel):
    scenario_time_utc: UtcTimestamp
    tracking: TrackMetrics
    communication: CommunicationMetrics
    sizes: SizeEstimateList
    conjunctions: ConjunctionMetrics
    uncertainty_history: tuple[UncertaintyPoint, ...]
    evaluation: EvaluationSnapshot | None = None


class IncidentEvidence(FrozenModel):
    scenario_time_utc: UtcTimestamp
    event: ConjunctionDetail
    revisions: ConjunctionHistory
    mission: MissionEvidence
    disclaimer: str


class ScenarioSnapshot(FrozenModel):
    """Public ground view. Observations only come from validated ingestion."""

    scenario: Scenario
    clock: SimulationClock
    observations: tuple[Observation, ...]
    link: LinkStatus
    tracks: tuple[TrackSummary, ...] = ()
    active_conjunctions: tuple[ConjunctionSummary, ...] = ()
    size_estimates: tuple[SizeEstimate, ...] = ()


class LegacyObservationResponse(FrozenModel):
    """Keep the Milestone 1 endpoint contract available for existing clients."""

    object_id: str
    sample_id: int
    observed_at: UtcTimestamp
    position_km: Vector3
    noise_sigma_km: float
