from collections import Counter
from datetime import timedelta
from math import isclose, sqrt

from app.models import ObjectKind
from app.simulation import (
    EARTH_MU_KM3_S2,
    OBSERVATION_STEP_SIM_S,
    ORBIT_RADIUS_KM,
    POSITION_SIGMA_KM,
    SIMULATION_SPEED,
    SHARD_DESIRED_TCA_SIM_S,
    SHARD_INITIAL_RELATIVE_POSITION_KM,
    SHARD_MISS_VECTOR_KM,
    SHARD_RELATIVE_VELOCITY_KM_S,
    ScenarioEngine,
)


class FakeMonotonic:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_silent_shard_has_exact_seeded_object_mix() -> None:
    wall = FakeMonotonic()
    engine = ScenarioEngine(seed=2402, monotonic_source=wall)
    snapshot = engine.snapshot()
    counts = Counter(obj.kind for obj in snapshot.scenario.objects)

    assert snapshot.scenario.name == "Silent Shard"
    assert snapshot.scenario.seed == 2402
    assert len(snapshot.scenario.objects) == len(snapshot.observations) == 10
    assert len({obj.object_id for obj in snapshot.scenario.objects}) == 10
    assert counts == {ObjectKind.PROTECTED: 1, ObjectKind.DEBRIS: 8, ObjectKind.HAZARDOUS: 1}
    assert snapshot.scenario.objects[0].object_id == "SAT-01"
    assert snapshot.scenario.objects[-1].object_id == "SHARD-09"
    assert ScenarioEngine(seed=2402, monotonic_source=wall).snapshot().observations == snapshot.observations
    assert ScenarioEngine(seed=2403, monotonic_source=wall).snapshot().observations[1] != snapshot.observations[1]


def test_reset_replays_identical_observations_and_stops_clock() -> None:
    wall = FakeMonotonic()
    engine = ScenarioEngine(monotonic_source=wall)
    first = engine.reset()
    wall.advance(10)
    assert engine.snapshot() == first

    engine.start()
    wall.advance(2.1)
    assert engine.snapshot().observations != first.observations
    assert engine.reset() == first
    assert engine.reset() == first
    assert first.clock.elapsed_sim_seconds == 0
    assert not first.clock.running


def test_pause_and_resume_preserve_scenario_time() -> None:
    wall = FakeMonotonic()
    engine = ScenarioEngine(monotonic_source=wall)
    wall.advance(2)
    paused = engine.pause()
    assert paused.clock.elapsed_sim_seconds == 2 * SIMULATION_SPEED
    assert not paused.clock.running

    wall.advance(5)
    assert engine.snapshot() == paused
    resumed = engine.start()
    assert resumed.clock.scenario_time_utc == paused.clock.scenario_time_utc
    assert resumed.clock.running

    wall.advance(1.5)
    later = engine.snapshot()
    assert later.clock.elapsed_sim_seconds == paused.clock.elapsed_sim_seconds + 1.5 * SIMULATION_SPEED
    assert later.clock.scenario_time_utc - paused.clock.scenario_time_utc == timedelta(seconds=45)
    assert later.observations[0].sample_id == int(later.clock.elapsed_sim_seconds // OBSERVATION_STEP_SIM_S) + 1


def test_truth_is_private_and_measurements_have_km_km_s_and_utc_units() -> None:
    wall = FakeMonotonic()
    engine = ScenarioEngine(monotonic_source=wall)
    snapshot = engine.reset()
    truth = engine._truth_state("SAT-01", 0)
    measured = snapshot.observations[0].measured_state

    assert isclose(sqrt(sum(value**2 for value in truth.position_km)), ORBIT_RADIUS_KM)
    assert isclose(sqrt(sum(value**2 for value in truth.velocity_km_s)), sqrt(EARTH_MU_KM3_S2 / ORBIT_RADIUS_KM))
    assert measured.position_km != truth.position_km
    assert measured.velocity_km_s != truth.velocity_km_s
    assert snapshot.observations[0].position_sigma_km == POSITION_SIGMA_KM
    assert snapshot.observations[0].observed_at_utc.utcoffset() == timedelta(0)
    assert snapshot.clock.scenario_time_utc.utcoffset() == timedelta(0)
    serialized = snapshot.model_dump_json()
    for private_key in ('"truth"', '"initial_state"', '"radius_km"', '"ascending_node_rad"'):
        assert private_key not in serialized


def test_calibrated_shard_initial_geometry_and_interior_true_tca() -> None:
    import numpy as np

    engine = ScenarioEngine()
    initial = np.asarray(SHARD_INITIAL_RELATIVE_POSITION_KM)
    miss = np.asarray(SHARD_MISS_VECTOR_KM)
    velocity = np.asarray(SHARD_RELATIVE_VELOCITY_KM_S)
    np.testing.assert_allclose(initial, miss - velocity * SHARD_DESIRED_TCA_SIM_S)
    assert abs(float(miss @ velocity)) < 1e-12
    assert 480 <= SHARD_DESIRED_TCA_SIM_S <= 720
    assert SHARD_DESIRED_TCA_SIM_S < 900

    def separation(at: float) -> float:
        sat = np.asarray(engine._truth_state("SAT-01", at).position_km)
        shard = np.asarray(engine._truth_state("SHARD-09", at).position_km)
        return float(np.linalg.norm(shard - sat))

    for at in (0, 300, 600, 900):
        sat = engine._truth_state("SAT-01", at)
        shard = engine._truth_state("SHARD-09", at)
        np.testing.assert_allclose(
            np.asarray(shard.position_km) - np.asarray(sat.position_km), initial + velocity * at,
        )
        np.testing.assert_allclose(
            np.asarray(shard.velocity_km_s) - np.asarray(sat.velocity_km_s), velocity,
        )
    assert separation(600) == 1.0
    assert separation(599) > separation(600)
    assert separation(601) > separation(600)
    assert separation(0) > 100
    assert separation(900) > 50
