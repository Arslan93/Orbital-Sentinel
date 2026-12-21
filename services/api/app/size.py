"""Ground-only inversion of delivered synthetic optical evidence."""

from datetime import datetime
from math import isfinite, sqrt
from statistics import median

from .models import BrightnessEvidence, ObservationEnvelope, SizeEstimate


OPTICAL_SCALE = 10_000.0  # normalized signal · km² / m²
REFLECTIVITY_MIN = 0.2
REFLECTIVITY_MAX = 0.8
SIGNAL_SIGMA_MULTIPLIER = 2.0
RANGE_SIGMA_MULTIPLIER = 2.0


def invert_signal(evidence: BrightnessEvidence) -> tuple[float, float]:
    """Conservative diameter interval in metres, including range uncertainty."""
    values = (
        evidence.signal, evidence.signal_sigma,
        evidence.measured_range_km, evidence.range_sigma_km,
    )
    if not all(isfinite(value) for value in values) or evidence.signal < 0 or (
        evidence.signal_sigma <= 0 or evidence.measured_range_km <= 0 or evidence.range_sigma_km <= 0
    ):
        raise ValueError("invalid optical evidence")
    lower_signal = max(0.0, evidence.signal - SIGNAL_SIGMA_MULTIPLIER * evidence.signal_sigma)
    upper_signal = evidence.signal + SIGNAL_SIGMA_MULTIPLIER * evidence.signal_sigma
    lower_range = max(0.0, evidence.measured_range_km - RANGE_SIGMA_MULTIPLIER * evidence.range_sigma_km)
    upper_range = evidence.measured_range_km + RANGE_SIGMA_MULTIPLIER * evidence.range_sigma_km
    lower = sqrt(lower_signal * lower_range**2 / (OPTICAL_SCALE * REFLECTIVITY_MAX))
    upper = sqrt(upper_signal * upper_range**2 / (OPTICAL_SCALE * REFLECTIVITY_MIN))
    if not isfinite(lower) or not isfinite(upper):
        raise ValueError("nonfinite diameter interval")
    return lower, upper


class SizeEstimator:
    """Consumes only accepted ground envelopes; median endpoints resist outliers."""

    def __init__(self, debris_ids: set[str]) -> None:
        self._debris_ids = debris_ids
        self._evidence: dict[str, list[tuple[datetime, float, float]]] = {
            object_id: [] for object_id in debris_ids
        }
        self._seen_ids: set[str] = set()

    def accept(self, envelope: ObservationEnvelope) -> None:
        observation = envelope.observation
        if (
            observation.object_id not in self._debris_ids
            or observation.brightness is None
            or envelope.observation_id in self._seen_ids
        ):
            return
        lower, upper = invert_signal(observation.brightness)
        self._seen_ids.add(envelope.observation_id)
        self._evidence[observation.object_id].append((observation.observed_at_utc, lower, upper))

    def summary(self, object_id: str, now_utc: datetime) -> SizeEstimate | None:
        if object_id not in self._debris_ids:
            return None
        entries = self._evidence[object_id]
        lower = float(median(item[1] for item in entries)) if entries else 0.0
        upper = float(median(item[2] for item in entries)) if entries else 0.0
        last = max((item[0] for item in entries), default=None)
        age = max(0.0, (now_utc - last).total_seconds()) if last else None
        return SizeEstimate(
            object_id=object_id,
            diameter_min_m=lower,
            diameter_max_m=upper,
            interval_width_m=max(0.0, upper - lower),
            evidence_count=len(entries),
            last_observed_at_utc=last,
            data_age_sim_s=age,
            stale=age is None or age > 60,
            reflectivity_min=REFLECTIVITY_MIN,
            reflectivity_max=REFLECTIVITY_MAX,
            signal_sigma_multiplier=SIGNAL_SIGMA_MULTIPLIER,
            range_sigma_multiplier=RANGE_SIGMA_MULTIPLIER,
            optical_scale=OPTICAL_SCALE,
        )

    def summaries(self, now_utc: datetime) -> tuple[SizeEstimate, ...]:
        return tuple(self.summary(object_id, now_utc) for object_id in sorted(self._debris_ids))
