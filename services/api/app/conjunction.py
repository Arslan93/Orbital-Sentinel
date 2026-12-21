"""Track-only constant-velocity conjunction screening and demo risk bands.

No simulator, observation, ground queue, or truth dependency belongs here.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from math import sqrt

import numpy as np

from .models import (
    ConjunctionConfig,
    ConjunctionDetail,
    ConjunctionEvidence,
    ConjunctionHistory,
    ConjunctionHistoryEntry,
    ConjunctionList,
    ConjunctionMetrics,
    ConjunctionState,
    ConjunctionSummary,
    DistancePoint,
    ObjectKind,
    RiskBand,
    SpaceObject,
    TrackLifecycle,
    TrackSummary,
)
from .tracker import TrackNumericalError, predict

_SEVERITY = {
    RiskBand.LOW: 0,
    RiskBand.MEDIUM: 1,
    RiskBand.HIGH: 2,
    RiskBand.CRITICAL: 3,
}
_ACTIVE = {ConjunctionState.OPEN, ConjunctionState.MONITORING, ConjunctionState.ACKNOWLEDGED}


def analytical_tca(relative_position: np.ndarray, relative_velocity: np.ndarray, horizon_sim_s: float) -> float:
    """Closest approach of r + v*t over the closed future interval."""
    if (
        relative_position.shape != (3,)
        or relative_velocity.shape != (3,)
        or not np.all(np.isfinite(relative_position))
        or not np.all(np.isfinite(relative_velocity))
        or not np.isfinite(horizon_sim_s)
        or horizon_sim_s <= 0
    ):
        raise ValueError("invalid relative geometry or horizon")
    speed_squared = float(relative_velocity @ relative_velocity)
    if speed_squared <= 1e-18:
        return 0.0
    return float(np.clip(-float(relative_position @ relative_velocity) / speed_squared, 0, horizon_sim_s))


def normalized_miss(relative_at_tca: np.ndarray, combined_position_covariance: np.ndarray) -> tuple[float, float]:
    """Return a finite diagnostic distance and conservative largest-axis sigma.

    A tiny positive eigenvalue floor prevents singular covariance from creating
    NaNs or an artificial zero normalized distance.
    """
    if (
        relative_at_tca.shape != (3,)
        or combined_position_covariance.shape != (3, 3)
        or not np.all(np.isfinite(relative_at_tca))
        or not np.all(np.isfinite(combined_position_covariance))
    ):
        raise ValueError("nonfinite miss vector or covariance")
    matrix = (combined_position_covariance + combined_position_covariance.T) / 2
    eigenvalues, eigenvectors = np.linalg.eigh(matrix)
    if float(eigenvalues.min()) < -1e-8:
        raise ValueError("negative combined covariance")
    eigenvalues = np.maximum(eigenvalues, 0.0)
    largest = float(eigenvalues.max())
    floor = max(1e-6, largest * 1e-9)
    regularized = np.maximum(eigenvalues, floor)
    coordinates = eigenvectors.T @ relative_at_tca
    square = float(np.sum(coordinates**2 / regularized))
    return sqrt(max(0.0, square)), sqrt(largest)


def risk_band(guarded_miss_km: float, seconds_to_tca: float, config: ConjunctionConfig) -> RiskBand:
    if (
        not np.isfinite(guarded_miss_km)
        or guarded_miss_km < 0
        or not np.isfinite(seconds_to_tca)
        or seconds_to_tca < 0
    ):
        raise ValueError("invalid guarded miss distance or TCA lead")
    if guarded_miss_km <= config.critical_guarded_miss_km and seconds_to_tca <= config.critical_lead_sim_s:
        return RiskBand.CRITICAL
    if guarded_miss_km <= config.high_guarded_miss_km and seconds_to_tca <= config.high_lead_sim_s:
        return RiskBand.HIGH
    if guarded_miss_km <= config.medium_guarded_miss_km:
        return RiskBand.MEDIUM
    return RiskBand.LOW


@dataclass
class _Event:
    summary: ConjunctionSummary
    evidence: ConjunctionEvidence
    history: list[ConjunctionHistoryEntry] = field(default_factory=list)


class ConjunctionService:
    """Consumes only track summaries and object kind metadata."""

    def __init__(self, objects: tuple[SpaceObject, ...], config: ConjunctionConfig | None = None) -> None:
        self.config = config or ConjunctionConfig()
        self._protected_ids = tuple(obj.object_id for obj in objects if obj.kind == ObjectKind.PROTECTED)
        self._debris_ids = tuple(obj.object_id for obj in objects if obj.kind != ObjectKind.PROTECTED)
        self._events: dict[str, _Event] = {}

    def _candidate(
        self, protected: TrackSummary, debris: TrackSummary, now_utc: datetime
    ) -> tuple[ConjunctionSummary, ConjunctionEvidence] | None:
        config = self.config
        protected_position = np.asarray(protected.estimated_state.position_km, dtype=float)
        debris_position = np.asarray(debris.estimated_state.position_km, dtype=float)
        protected_velocity = np.asarray(protected.estimated_state.velocity_km_s, dtype=float)
        debris_velocity = np.asarray(debris.estimated_state.velocity_km_s, dtype=float)
        relative_position = debris_position - protected_position
        relative_velocity = debris_velocity - protected_velocity
        relative_speed = float(np.linalg.norm(relative_velocity))
        samples = np.arange(0.0, config.horizon_sim_s, config.coarse_step_sim_s)
        times = np.append(samples, config.horizon_sim_s)
        coarse_distances = np.linalg.norm(
            relative_position[None, :] + times[:, None] * relative_velocity[None, :], axis=1
        )
        coarse_min = float(coarse_distances.min())
        # The half-step travel allowance keeps a narrow crossing from slipping between samples.
        if coarse_min > config.screen_distance_km + relative_speed * config.coarse_step_sim_s / 2:
            return None
        tca_s = analytical_tca(relative_position, relative_velocity, config.horizon_sim_s)
        relative_at_tca = relative_position + tca_s * relative_velocity
        miss = float(np.linalg.norm(relative_at_tca))
        if miss > config.screen_distance_km:
            return None

        protected_state = np.asarray(
            (*protected.estimated_state.position_km, *protected.estimated_state.velocity_km_s), dtype=float
        )
        debris_state = np.asarray(
            (*debris.estimated_state.position_km, *debris.estimated_state.velocity_km_s), dtype=float
        )
        _, protected_covariance = predict(
            protected_state, np.asarray(protected.covariance), tca_s,
            acceleration_sigma_km_s2=config.forecast_acceleration_sigma_km_s2,
        )
        _, debris_covariance = predict(
            debris_state, np.asarray(debris.covariance), tca_s,
            acceleration_sigma_km_s2=config.forecast_acceleration_sigma_km_s2,
        )
        combined = protected_covariance[:3, :3] + debris_covariance[:3, :3]
        normalized, sigma = normalized_miss(relative_at_tca, combined)
        allowance = min(
            config.uncertainty_sigma_multiplier * sigma,
            config.max_uncertainty_allowance_km,
        )
        guarded = max(0.0, miss - allowance)
        band = risk_band(guarded, tca_s, config)
        max_age = max(protected.data_age_sim_s, debris.data_age_sim_s)
        stale = max_age > 60 or protected.status in (TrackLifecycle.COASTING, TrackLifecycle.LOST) or debris.status in (
            TrackLifecycle.COASTING, TrackLifecycle.LOST
        )
        event_id = f"CJT-{protected.object_id}-{debris.object_id}"
        summary = ConjunctionSummary(
            event_id=event_id,
            protected_id=protected.object_id,
            debris_id=debris.object_id,
            band=band,
            state=ConjunctionState.OPEN,
            first_detected_at_utc=now_utc,
            tca_utc=now_utc + timedelta(seconds=tca_s),
            seconds_to_tca=tca_s,
            first_detection_lead_time_sim_s=tca_s,
            miss_distance_km=miss,
            relative_speed_km_s=relative_speed,
            combined_position_sigma_km=sigma,
            guarded_miss_distance_km=guarded,
            normalized_miss_distance=normalized,
            max_track_age_sim_s=max_age,
            stale=stale,
            revision_count=1,
        )
        curve_times = np.linspace(0.0, config.horizon_sim_s, 61)
        curve = tuple(
            DistancePoint(
                offset_sim_s=float(offset),
                distance_km=float(np.linalg.norm(relative_position + offset * relative_velocity)),
            )
            for offset in curve_times
        )
        evidence = ConjunctionEvidence(
            protected_status=protected.status,
            debris_status=debris.status,
            protected_position_km=tuple(float(value) for value in protected_position),
            debris_position_km=tuple(float(value) for value in debris_position),
            protected_velocity_km_s=tuple(float(value) for value in protected_velocity),
            debris_velocity_km_s=tuple(float(value) for value in debris_velocity),
            protected_tca_position_km=tuple(float(value) for value in protected_position + tca_s * protected_velocity),
            debris_tca_position_km=tuple(float(value) for value in debris_position + tca_s * debris_velocity),
            relative_position_km=tuple(float(value) for value in relative_position),
            relative_velocity_km_s=tuple(float(value) for value in relative_velocity),
            combined_position_covariance_km2=tuple(tuple(float(value) for value in row) for row in combined),
            coarse_min_distance_km=coarse_min,
            reasons=(
                f"Coarse-screen minimum {coarse_min:.1f} km within {config.screen_distance_km:.1f} km demo screen.",
                f"Nominal miss {miss:.1f} km minus capped uncertainty allowance {allowance:.1f} km "
                f"(min({config.uncertainty_sigma_multiplier:g}σ, {config.max_uncertainty_allowance_km:g} km)) "
                f"gives guarded miss {guarded:.1f} km.",
                f"{band.value} band follows guarded-miss and TCA-lead thresholds; normalized miss "
                f"{normalized:.1f} is diagnostic, not collision probability.",
                f"Track ages up to {max_age:.1f} simulated seconds; stale={stale}.",
            ),
            distance_curve=curve,
        )
        return summary, evidence

    def _append_history(self, event: _Event, now_utc: datetime, kind: str, reason: str) -> None:
        summary = event.summary
        entry = ConjunctionHistoryEntry(
            revision=len(event.history) + 1,
            at_utc=now_utc,
            kind=kind,
            state=summary.state,
            band=summary.band,
            reason=reason,
            miss_distance_km=summary.miss_distance_km,
            guarded_miss_distance_km=summary.guarded_miss_distance_km,
        )
        event.history.append(entry)
        event.summary = summary.model_copy(update={"revision_count": len(event.history)})

    def update(self, tracks: tuple[TrackSummary, ...], now_utc: datetime) -> tuple[ConjunctionSummary, ...]:
        by_id = {track.object_id: track for track in tracks}
        seen: set[str] = set()
        for protected_id in self._protected_ids:
            protected = by_id.get(protected_id)
            if protected is None or protected.accepted_count < 3:
                continue
            for debris_id in self._debris_ids:
                debris = by_id.get(debris_id)
                if debris is None or debris.accepted_count < 3:
                    continue
                try:
                    candidate = self._candidate(protected, debris, now_utc)
                except (ValueError, TrackNumericalError, FloatingPointError, OverflowError):
                    continue
                if candidate is None:
                    continue
                proposed, evidence = candidate
                seen.add(proposed.event_id)
                event = self._events.get(proposed.event_id)
                if event is None:
                    event = _Event(summary=proposed, evidence=evidence)
                    self._events[proposed.event_id] = event
                    self._append_history(event, now_utc, "CREATED", "Pair passed coarse screen and analytical TCA refinement")
                    continue
                previous = event.summary
                state = previous.state
                if state == ConjunctionState.CLEARED:
                    state = ConjunctionState.OPEN
                elif state == ConjunctionState.PASSED and proposed.seconds_to_tca > 0:
                    state = ConjunctionState.OPEN
                elif proposed.band != previous.band and _SEVERITY[proposed.band] > _SEVERITY[previous.band]:
                    state = ConjunctionState.OPEN
                elif state == ConjunctionState.OPEN and now_utc > previous.first_detected_at_utc:
                    state = ConjunctionState.MONITORING
                event.summary = proposed.model_copy(update={
                    "state": state,
                    "first_detected_at_utc": previous.first_detected_at_utc,
                    "first_detection_lead_time_sim_s": previous.first_detection_lead_time_sim_s,
                    "revision_count": previous.revision_count,
                })
                event.evidence = evidence
                if proposed.band != previous.band:
                    self._append_history(
                        event, now_utc, "BAND_REVISED",
                        f"Guarded miss crossed from {previous.band.value} to {proposed.band.value}",
                    )
                if state != previous.state:
                    self._append_history(event, now_utc, "STATE_CHANGED", f"{previous.state.value} → {state.value}")
        for event_id, event in self._events.items():
            if event_id not in seen and event.summary.state in _ACTIVE:
                previous = event.summary
                passed = (
                    not previous.stale
                    and previous.seconds_to_tca <= 1e-9
                    and now_utc > previous.tca_utc + timedelta(seconds=self.config.pass_grace_sim_s)
                )
                event.summary = previous.model_copy(update={
                    "state": ConjunctionState.PASSED if passed else ConjunctionState.CLEARED
                })
                self._append_history(
                    event, now_utc, "STATE_CHANGED",
                    "Predicted encounter passed and pair left the screen"
                    if passed else "Pair no longer passes the demo screen",
                )
        return self.active()

    def active(self) -> tuple[ConjunctionSummary, ...]:
        return tuple(
            sorted(
                (event.summary for event in self._events.values() if event.summary.state in _ACTIVE),
                key=lambda item: (-_SEVERITY[item.band], item.tca_utc, item.event_id),
            )
        )

    def list(self) -> ConjunctionList:
        return ConjunctionList(events=tuple(sorted(
            (event.summary for event in self._events.values()),
            key=lambda item: (item.state not in _ACTIVE, -_SEVERITY[item.band], item.tca_utc, item.event_id),
        )))

    def detail(self, event_id: str) -> ConjunctionDetail | None:
        event = self._events.get(event_id)
        if event is None:
            return None
        return ConjunctionDetail(summary=event.summary, evidence=event.evidence, config=self.config)

    def history(self, event_id: str) -> ConjunctionHistory | None:
        event = self._events.get(event_id)
        if event is None:
            return None
        return ConjunctionHistory(event_id=event_id, entries=tuple(event.history))

    def acknowledge(self, event_id: str, now_utc: datetime) -> ConjunctionDetail | None:
        event = self._events.get(event_id)
        if event is None:
            return None
        if event.summary.state in (ConjunctionState.CLEARED, ConjunctionState.PASSED):
            return self.detail(event_id)
        if event.summary.state != ConjunctionState.ACKNOWLEDGED:
            event.summary = event.summary.model_copy(update={"state": ConjunctionState.ACKNOWLEDGED})
            self._append_history(event, now_utc, "STATE_CHANGED", "Alert acknowledged by operator")
        return self.detail(event_id)

    def metrics(self) -> ConjunctionMetrics:
        events = tuple(event.summary for event in self._events.values())
        active = tuple(event for event in events if event.state in _ACTIVE)
        return ConjunctionMetrics(
            total_events=len(events),
            active_events=len(active),
            low=sum(event.band == RiskBand.LOW for event in active),
            medium=sum(event.band == RiskBand.MEDIUM for event in active),
            high=sum(event.band == RiskBand.HIGH for event in active),
            critical=sum(event.band == RiskBand.CRITICAL for event in active),
            acknowledged=sum(event.state == ConjunctionState.ACKNOWLEDGED for event in events),
            cleared=sum(event.state == ConjunctionState.CLEARED for event in events),
            passed=sum(event.state == ConjunctionState.PASSED for event in events),
        )
