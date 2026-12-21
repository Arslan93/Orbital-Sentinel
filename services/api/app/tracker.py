"""Ground-only six-state constant-velocity Kalman tracking.

This module intentionally has no simulator import or truth access.
"""

from dataclasses import dataclass
from datetime import datetime
from math import sqrt

import numpy as np

from .models import (
    Observation,
    ObservationEnvelope,
    StateVector,
    TrackHistory,
    TrackHistoryEntry,
    TrackLifecycle,
    TrackMetrics,
    TrackRejection,
    TrackRejectionList,
    TrackSummary,
)

ACCELERATION_SIGMA_KM_S2 = 0.01
NIS_GATE_6D = 24.0
COASTING_AFTER_SIM_S = 60.0
LOST_AFTER_SIM_S = 180.0
CONFIRM_AFTER_UPDATES = 3
_IDENTITY = np.eye(6)
_IDENTITY3 = np.eye(3)


class TrackNumericalError(ValueError):
    """A measurement or covariance cannot be safely used."""


def _finite_vector(observation: Observation) -> np.ndarray:
    values = np.asarray(
        (*observation.measured_state.position_km, *observation.measured_state.velocity_km_s),
        dtype=float,
    )
    if values.shape != (6,) or not np.all(np.isfinite(values)):
        raise TrackNumericalError("NONFINITE_MEASUREMENT")
    sigmas = (observation.position_sigma_km, observation.velocity_sigma_km_s)
    if not all(np.isfinite(value) and value > 0 for value in sigmas):
        raise TrackNumericalError("INVALID_MEASUREMENT_COVARIANCE")
    return values


def measurement_covariance(observation: Observation) -> np.ndarray:
    _finite_vector(observation)
    covariance = np.diag(
        [observation.position_sigma_km**2] * 3
        + [observation.velocity_sigma_km_s**2] * 3
    )
    validate_covariance(covariance)
    return covariance


def validate_covariance(covariance: np.ndarray) -> None:
    if covariance.shape != (6, 6) or not np.all(np.isfinite(covariance)):
        raise TrackNumericalError("NONFINITE_COVARIANCE")
    if not np.allclose(covariance, covariance.T, rtol=1e-9, atol=1e-9):
        raise TrackNumericalError("NONSYMMETRIC_COVARIANCE")
    if np.linalg.eigvalsh(covariance).min() < -1e-8:
        raise TrackNumericalError("NON_POSITIVE_COVARIANCE")


def predict(
    state: np.ndarray,
    covariance: np.ndarray,
    dt_sim_s: float,
    *,
    acceleration_sigma_km_s2: float = ACCELERATION_SIGMA_KM_S2,
) -> tuple[np.ndarray, np.ndarray]:
    validate_covariance(covariance)
    if (
        state.shape != (6,)
        or not np.all(np.isfinite(state))
        or not np.isfinite(dt_sim_s)
        or dt_sim_s < 0
        or not np.isfinite(acceleration_sigma_km_s2)
        or acceleration_sigma_km_s2 < 0
    ):
        raise TrackNumericalError("INVALID_PREDICTION")
    transition = _IDENTITY.copy()
    transition[:3, 3:] = dt_sim_s * _IDENTITY3
    q = acceleration_sigma_km_s2**2
    process = np.zeros((6, 6))
    process[:3, :3] = q * dt_sim_s**4 / 4 * _IDENTITY3
    process[:3, 3:] = q * dt_sim_s**3 / 2 * _IDENTITY3
    process[3:, :3] = process[:3, 3:]
    process[3:, 3:] = q * dt_sim_s**2 * _IDENTITY3
    projected_state = transition @ state
    projected_covariance = transition @ covariance @ transition.T + process
    projected_covariance = (projected_covariance + projected_covariance.T) / 2
    validate_covariance(projected_covariance)
    if not np.all(np.isfinite(projected_state)):
        raise TrackNumericalError("NONFINITE_PREDICTION")
    return projected_state, projected_covariance


def update(
    predicted_state: np.ndarray,
    predicted_covariance: np.ndarray,
    observation: Observation,
) -> tuple[np.ndarray, np.ndarray, float, float, float]:
    measurement = _finite_vector(observation)
    measurement_noise = measurement_covariance(observation)
    validate_covariance(predicted_covariance)
    residual = measurement - predicted_state
    innovation = predicted_covariance + measurement_noise
    try:
        solved = np.linalg.solve(innovation, residual)
        nis = float(residual @ solved)
        gain = np.linalg.solve(innovation, predicted_covariance.T).T
    except np.linalg.LinAlgError as exc:
        raise TrackNumericalError("SINGULAR_INNOVATION") from exc
    if not np.isfinite(nis) or nis < 0:
        raise TrackNumericalError("INVALID_NIS")
    if nis > NIS_GATE_6D:
        raise TrackNumericalError("NIS_GATE_EXCEEDED")
    state = predicted_state + gain @ residual
    # Joseph form preserves symmetry and positive semidefiniteness under rounding.
    remainder = _IDENTITY - gain
    covariance = remainder @ predicted_covariance @ remainder.T + gain @ measurement_noise @ gain.T
    covariance = (covariance + covariance.T) / 2
    validate_covariance(covariance)
    if not np.all(np.isfinite(state)):
        raise TrackNumericalError("NONFINITE_UPDATE")
    return state, covariance, nis, float(np.linalg.norm(residual[:3])), float(np.linalg.norm(residual[3:]))


def _state_vector(values: np.ndarray) -> StateVector:
    return StateVector(
        position_km=tuple(float(value) for value in values[:3]),
        velocity_km_s=tuple(float(value) for value in values[3:]),
    )


def _covariance_tuple(values: np.ndarray):
    return tuple(tuple(float(value) for value in row) for row in values)


@dataclass
class _FilterState:
    values: np.ndarray
    covariance: np.ndarray
    at_utc: datetime
    last_accepted_at_utc: datetime
    accepted: int
    rejected: int
    residual_position_km: float | None
    residual_velocity_km_s: float | None
    last_nis: float | None


class TrackManager:
    """Consumes only envelopes returned as accepted by ground ingestion."""

    def __init__(self, object_ids: set[str]) -> None:
        self._object_ids = object_ids
        self._records: dict[str, list[ObservationEnvelope]] = {object_id: [] for object_id in object_ids}
        self._states: dict[str, _FilterState] = {}
        self._history: dict[str, list[TrackHistoryEntry]] = {object_id: [] for object_id in object_ids}
        self._rejections: dict[str, list[TrackRejection]] = {object_id: [] for object_id in object_ids}
        self._seen_ids: set[str] = set()

    def accept(self, envelope: ObservationEnvelope) -> None:
        object_id = envelope.observation.object_id
        if object_id not in self._object_ids or envelope.observation_id in self._seen_ids:
            return
        self._seen_ids.add(envelope.observation_id)
        records = self._records[object_id]
        is_late = bool(records and envelope.observation.observed_at_utc < records[-1].observation.observed_at_utc)
        records.append(envelope)
        if is_late:
            records.sort(key=lambda item: (item.observation.observed_at_utc, item.sequence_number))
            self._states.pop(object_id, None)
            self._history[object_id].clear()
            self._rejections[object_id].clear()
            for record in records:
                self._process(record)
        else:
            self._process(envelope)

    def _reject(self, envelope: ObservationEnvelope, reason: str, nis: float | None = None) -> None:
        object_id = envelope.observation.object_id
        self._rejections[object_id].append(TrackRejection(
            object_id=object_id,
            observation_id=envelope.observation_id,
            sequence_number=envelope.sequence_number,
            observed_at_utc=envelope.observation.observed_at_utc,
            reason=reason,
            nis=nis,
        ))
        state = self._states.get(object_id)
        if state is not None:
            state.rejected += 1

    def _process(self, envelope: ObservationEnvelope) -> None:
        observation = envelope.observation
        object_id = observation.object_id
        try:
            measurement = _finite_vector(observation)
            noise = measurement_covariance(observation)
            current = self._states.get(object_id)
            if current is None:
                state = _FilterState(
                    values=measurement.copy(),
                    covariance=noise.copy(),
                    at_utc=observation.observed_at_utc,
                    last_accepted_at_utc=observation.observed_at_utc,
                    accepted=1,
                    rejected=len(self._rejections[object_id]),
                    residual_position_km=0.0,
                    residual_velocity_km_s=0.0,
                    last_nis=None,
                )
                nis = None
                residual_position = 0.0
            else:
                dt = (observation.observed_at_utc - current.at_utc).total_seconds()
                predicted, covariance = predict(current.values, current.covariance, dt)
                # A rejected measurement still advances the filter's prediction epoch.
                current.values, current.covariance, current.at_utc = predicted, covariance, observation.observed_at_utc
                try:
                    updated, updated_covariance, nis, residual_position, residual_velocity = update(
                        predicted, covariance, observation
                    )
                except TrackNumericalError as exc:
                    if str(exc) == "NIS_GATE_EXCEEDED":
                        residual = measurement - predicted
                        innovation = covariance + noise
                        nis_value = float(residual @ np.linalg.solve(innovation, residual))
                        self._reject(envelope, str(exc), nis_value)
                    else:
                        self._reject(envelope, str(exc))
                    return
                current.values = updated
                current.covariance = updated_covariance
                current.last_accepted_at_utc = observation.observed_at_utc
                current.accepted += 1
                current.residual_position_km = residual_position
                current.residual_velocity_km_s = residual_velocity
                current.last_nis = nis
                state = current
            self._states[object_id] = state
            self._history[object_id].append(TrackHistoryEntry(
                observation_id=envelope.observation_id,
                sequence_number=envelope.sequence_number,
                observed_at_utc=observation.observed_at_utc,
                measurement_position_km=observation.measured_state.position_km,
                estimated_state=_state_vector(state.values),
                position_sigma_km=sqrt(float(np.linalg.eigvalsh(state.covariance[:3, :3]).max())),
                residual_position_km=residual_position,
                nis=nis,
            ))
        except TrackNumericalError as exc:
            self._reject(envelope, str(exc))

    def summary(self, object_id: str, at_utc: datetime) -> TrackSummary | None:
        state = self._states.get(object_id)
        if state is None:
            return None
        age = max(0.0, (at_utc - state.last_accepted_at_utc).total_seconds())
        projected, covariance = predict(
            state.values, state.covariance, max(0.0, (at_utc - state.at_utc).total_seconds())
        )
        if age > LOST_AFTER_SIM_S:
            status = TrackLifecycle.LOST
        elif age > COASTING_AFTER_SIM_S:
            status = TrackLifecycle.COASTING
        elif state.accepted >= CONFIRM_AFTER_UPDATES:
            status = TrackLifecycle.CONFIRMED
        else:
            status = TrackLifecycle.TENTATIVE
        return TrackSummary(
            object_id=object_id,
            status=status,
            estimated_at_utc=at_utc,
            last_observed_at_utc=state.last_accepted_at_utc,
            estimated_state=_state_vector(projected),
            covariance=_covariance_tuple(covariance),
            position_sigma_km=sqrt(float(np.linalg.eigvalsh(covariance[:3, :3]).max())),
            velocity_sigma_km_s=sqrt(float(np.linalg.eigvalsh(covariance[3:, 3:]).max())),
            data_age_sim_s=age,
            accepted_count=state.accepted,
            rejected_count=state.rejected,
            residual_position_km=state.residual_position_km,
            residual_velocity_km_s=state.residual_velocity_km_s,
            last_nis=state.last_nis,
        )

    def summaries(self, object_ids: tuple[str, ...], at_utc: datetime) -> tuple[TrackSummary, ...]:
        return tuple(summary for object_id in object_ids if (summary := self.summary(object_id, at_utc)) is not None)

    def history(self, object_id: str) -> TrackHistory:
        return TrackHistory(object_id=object_id, entries=tuple(self._history[object_id]))

    def rejections(self, object_id: str) -> TrackRejectionList:
        return TrackRejectionList(object_id=object_id, rejections=tuple(self._rejections[object_id]))

    def metrics(self, object_ids: tuple[str, ...], at_utc: datetime) -> TrackMetrics:
        summaries = self.summaries(object_ids, at_utc)
        return TrackMetrics(
            total_tracks=len(summaries),
            tentative=sum(item.status == TrackLifecycle.TENTATIVE for item in summaries),
            confirmed=sum(item.status == TrackLifecycle.CONFIRMED for item in summaries),
            coasting=sum(item.status == TrackLifecycle.COASTING for item in summaries),
            lost=sum(item.status == TrackLifecycle.LOST for item in summaries),
            accepted=sum(len(items) for items in self._history.values()),
            rejected=sum(len(items) for items in self._rejections.values()),
        )

    def has_object(self, object_id: str) -> bool:
        return object_id in self._object_ids
