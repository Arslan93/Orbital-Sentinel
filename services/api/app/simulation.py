"""Seeded Silent Shard scenario with private orbit and calibrated flyby truth."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from math import cos, pi, sin, sqrt
from threading import RLock
from time import monotonic
from typing import Callable

import numpy as np

from .models import (
    BrightnessEvidence,
    LegacyObservationResponse,
    ObjectKind,
    Observation,
    Scenario,
    GeneratedSnapshot,
    SimulationClock,
    SpaceObject,
    StateVector,
)


EARTH_RADIUS_KM = 6371.0
EARTH_MU_KM3_S2 = 398600.4418
ORBIT_RADIUS_KM = 7071.0
SIMULATION_SPEED = 30.0
OBSERVATION_STEP_SIM_S = 30.0
POSITION_SIGMA_KM = 8.0
VELOCITY_SIGMA_KM_S = 0.008
SCENARIO_EPOCH_UTC = datetime(2030, 1, 1, tzinfo=timezone.utc)
DEFAULT_SCENARIO_SEED = 2402
OPTICAL_SCALE = 10_000.0
RANGE_SIGMA_KM = 0.25
SHARD_DESIRED_TCA_SIM_S = 600.0
SHARD_RELATIVE_VELOCITY_KM_S = (0.2, 0.0, 0.0)
SHARD_MISS_VECTOR_KM = (0.0, 1.0, 0.0)
SHARD_INITIAL_RELATIVE_POSITION_KM = tuple(
    miss - velocity * SHARD_DESIRED_TCA_SIM_S
    for miss, velocity in zip(SHARD_MISS_VECTOR_KM, SHARD_RELATIVE_VELOCITY_KM_S)
)


@dataclass(frozen=True)
class _TruthOrbit:
    radius_km: float
    inclination_rad: float
    ascending_node_rad: float
    initial_phase_rad: float


def _make_scenario(seed: int, object_count: int = 10) -> Scenario:
    objects = [SpaceObject(object_id="SAT-01", name="Sentinel One", kind=ObjectKind.PROTECTED)]
    objects.extend(
        SpaceObject(object_id=f"DEB-{index:02d}", name=f"Debris {index:02d}", kind=ObjectKind.DEBRIS)
        for index in range(1, object_count - 1)
    )
    objects.append(SpaceObject(object_id="SHARD-09", name="Silent Shard", kind=ObjectKind.HAZARDOUS))
    return Scenario(
        scenario_id="silent-shard",
        name="Silent Shard",
        seed=seed,
        epoch_utc=SCENARIO_EPOCH_UTC,
        objects=tuple(objects),
    )


def _make_truth_orbits(seed: int, object_count: int = 10) -> dict[str, _TruthOrbit]:
    """Truth parameters never enter Scenario or a response model."""
    rng = np.random.default_rng(seed)
    orbits = {"SAT-01": _TruthOrbit(ORBIT_RADIUS_KM, 0.48, 0.0, 0.42)}
    for index in range(1, object_count - 1):
        orbits[f"DEB-{index:02d}"] = _TruthOrbit(
            radius_km=float(rng.uniform(EARTH_RADIUS_KM + 380, EARTH_RADIUS_KM + 1250)),
            inclination_rad=float(rng.uniform(0.12, 1.15)),
            ascending_node_rad=float(rng.uniform(-pi, pi)),
            initial_phase_rad=float(rng.uniform(-pi, pi)),
        )
    return orbits


class ScenarioEngine:
    """Thread-safe wall-clock control and deterministic observed snapshots."""

    def __init__(
        self,
        seed: int = DEFAULT_SCENARIO_SEED,
        monotonic_source: Callable[[], float] = monotonic,
        object_count: int = 10,
        time_scale: float = SIMULATION_SPEED,
    ) -> None:
        if object_count not in (10, 50) or time_scale <= 0:
            raise ValueError("unsupported scenario configuration")
        self.scenario = _make_scenario(seed, object_count)
        self._truth_orbits = _make_truth_orbits(seed, object_count)
        self._time_scale = time_scale
        photometry_rng = np.random.default_rng(np.random.SeedSequence([seed, 6042]))
        self._truth_photometry = {
            f"DEB-{index:02d}": (
                float(photometry_rng.uniform(0.15, 1.8)),
                float(photometry_rng.uniform(0.25, 0.7)),
            )
            for index in range(1, object_count - 1)
        }
        self._truth_photometry["SHARD-09"] = (0.8, 0.35)
        self._monotonic_source = monotonic_source
        self._lock = RLock()
        self._wall_anchor = monotonic_source()
        self._elapsed_at_anchor = 0.0
        self._running = True  # Preserve the original live-on-load slice.
        self._stop_at_sim_s: float | None = None

    def _elapsed_locked(self) -> float:
        if not self._running:
            return self._elapsed_at_anchor
        wall_delta = max(0.0, self._monotonic_source() - self._wall_anchor)
        elapsed = self._elapsed_at_anchor + wall_delta * self._time_scale
        if self._stop_at_sim_s is not None and elapsed >= self._stop_at_sim_s:
            self._elapsed_at_anchor = self._stop_at_sim_s
            self._stop_at_sim_s = None
            self._running = False
            return self._elapsed_at_anchor
        return elapsed

    def _truth_state(self, object_id: str, elapsed_sim_seconds: float) -> StateVector:
        """Internal truth, never serialized by the API."""
        if object_id == "SHARD-09":
            protected = self._truth_state("SAT-01", elapsed_sim_seconds)
            relative_position = tuple(
                initial + velocity * elapsed_sim_seconds
                for initial, velocity in zip(
                    SHARD_INITIAL_RELATIVE_POSITION_KM, SHARD_RELATIVE_VELOCITY_KM_S
                )
            )
            return StateVector(
                position_km=tuple(
                    position + offset for position, offset in zip(protected.position_km, relative_position)
                ),
                velocity_km_s=tuple(
                    velocity + offset
                    for velocity, offset in zip(protected.velocity_km_s, SHARD_RELATIVE_VELOCITY_KM_S)
                ),
            )
        orbit = self._truth_orbits[object_id]
        motion = sqrt(EARTH_MU_KM3_S2 / orbit.radius_km**3)
        phase = orbit.initial_phase_rad + elapsed_sim_seconds * motion
        cos_phase, sin_phase = cos(phase), sin(phase)
        cos_node, sin_node = cos(orbit.ascending_node_rad), sin(orbit.ascending_node_rad)
        cos_inc, sin_inc = cos(orbit.inclination_rad), sin(orbit.inclination_rad)
        radius, speed = orbit.radius_km, orbit.radius_km * motion
        return StateVector(
            position_km=(
                radius * (cos_node * cos_phase - sin_node * sin_phase * cos_inc),
                radius * (sin_node * cos_phase + cos_node * sin_phase * cos_inc),
                radius * sin_phase * sin_inc,
            ),
            velocity_km_s=(
                speed * (-cos_node * sin_phase - sin_node * cos_phase * cos_inc),
                speed * (-sin_node * sin_phase + cos_node * cos_phase * cos_inc),
                speed * cos_phase * sin_inc,
            ),
        )

    def _observation(self, object_id: str, object_index: int, tick: int) -> Observation:
        sample_time = tick * OBSERVATION_STEP_SIM_S
        truth = self._truth_state(object_id, sample_time)
        rng = np.random.default_rng(np.random.SeedSequence([self.scenario.seed, object_index, tick]))
        position_noise = rng.normal(0.0, POSITION_SIGMA_KM, size=3)
        velocity_noise = rng.normal(0.0, VELOCITY_SIGMA_KM_S, size=3)
        brightness = None
        if object_id in self._truth_photometry:
            diameter_m, reflectivity = self._truth_photometry[object_id]
            protected = self._truth_state("SAT-01", sample_time)
            range_km = max(0.05, float(np.linalg.norm(
                np.asarray(truth.position_km) - np.asarray(protected.position_km)
            )))
            true_signal = OPTICAL_SCALE * reflectivity * diameter_m**2 / range_km**2
            signal_sigma = max(0.002, 0.08 * true_signal)
            signal_rng = np.random.default_rng(np.random.SeedSequence([
                self.scenario.seed, object_index, tick, 6042,
            ]))
            brightness = BrightnessEvidence(
                signal=max(0.0, float(true_signal + signal_rng.normal(0, signal_sigma))),
                signal_sigma=signal_sigma,
                measured_range_km=max(0.05, float(range_km + signal_rng.normal(0, RANGE_SIGMA_KM))),
                range_sigma_km=RANGE_SIGMA_KM,
            )
        return Observation(
            object_id=object_id,
            sample_id=tick + 1,
            observed_at_utc=self.scenario.epoch_utc + timedelta(seconds=sample_time),
            measured_state=StateVector(
                position_km=tuple(float(value + noise) for value, noise in zip(truth.position_km, position_noise)),
                velocity_km_s=tuple(float(value + noise) for value, noise in zip(truth.velocity_km_s, velocity_noise)),
            ),
            position_sigma_km=POSITION_SIGMA_KM,
            velocity_sigma_km_s=VELOCITY_SIGMA_KM_S,
            brightness=brightness,
        )

    def observations_for_tick(self, tick: int) -> tuple[Observation, ...]:
        """Feed one complete simulator tick to the onboard queue."""
        if tick < 0:
            raise ValueError("tick must be nonnegative")
        return tuple(
            self._observation(obj.object_id, index, tick)
            for index, obj in enumerate(self.scenario.objects)
        )

    def _clock_locked(self) -> SimulationClock:
        elapsed = self._elapsed_locked()
        return SimulationClock(
            scenario_time_utc=self.scenario.epoch_utc + timedelta(seconds=elapsed),
            elapsed_sim_seconds=elapsed,
            speed=self._time_scale,
            running=self._running,
        )

    def clock(self) -> SimulationClock:
        with self._lock:
            return self._clock_locked()

    def _snapshot_locked(self) -> GeneratedSnapshot:
        clock = self._clock_locked()
        tick = int(clock.elapsed_sim_seconds // OBSERVATION_STEP_SIM_S)
        return GeneratedSnapshot(
            scenario=self.scenario,
            clock=clock,
            observations=self.observations_for_tick(tick),
        )

    def snapshot(self) -> GeneratedSnapshot:
        with self._lock:
            return self._snapshot_locked()

    def start(self, stop_at_sim_s: float | None = None) -> GeneratedSnapshot:
        with self._lock:
            if stop_at_sim_s is not None:
                if stop_at_sim_s <= self._elapsed_locked():
                    raise ValueError("presenter stop must be in the future")
                self._stop_at_sim_s = stop_at_sim_s
            if not self._running:
                self._wall_anchor = self._monotonic_source()
                self._running = True
            return self._snapshot_locked()

    def pause(self) -> GeneratedSnapshot:
        with self._lock:
            if self._running:
                self._elapsed_at_anchor = self._elapsed_locked()
                self._running = False
            self._stop_at_sim_s = None
            return self._snapshot_locked()

    def reset(self) -> GeneratedSnapshot:
        with self._lock:
            self._elapsed_at_anchor = 0.0
            self._wall_anchor = self._monotonic_source()
            self._running = False
            self._stop_at_sim_s = None
            return self._snapshot_locked()

    def legacy_observation(self) -> LegacyObservationResponse:
        observation = self.snapshot().observations[0]
        return LegacyObservationResponse(
            object_id=observation.object_id,
            sample_id=observation.sample_id,
            observed_at=observation.observed_at_utc,
            position_km=observation.measured_state.position_km,
            noise_sigma_km=observation.position_sigma_km,
        )
