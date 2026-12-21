from math import isfinite

import numpy as np
import pytest

from app.communication import MissionPipeline
from app.models import LinkConfig, LinkMode, ObservationEnvelope, StateVector, TrackLifecycle
from app.simulation import ScenarioEngine
from app.tracker import (
    NIS_GATE_6D,
    TrackManager,
    TrackNumericalError,
    measurement_covariance,
    predict,
    update,
    validate_covariance,
)


class FakeMonotonic:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def make_pipeline() -> tuple[MissionPipeline, FakeMonotonic]:
    wall = FakeMonotonic()
    return MissionPipeline(ScenarioEngine(monotonic_source=wall), wall), wall


def envelope(observation, sequence: int) -> ObservationEnvelope:
    return ObservationEnvelope(
        observation_id=f"silent-shard:{observation.object_id}:{observation.sample_id}",
        sequence_number=sequence,
        observation=observation,
    )


def test_constant_velocity_prediction_and_nonzero_process_noise() -> None:
    state = np.array([10.0, 20.0, 30.0, 1.0, -2.0, 0.5])
    covariance = np.eye(6)
    projected, grown = predict(state, covariance, 10.0)
    np.testing.assert_allclose(projected, [20, 0, 35, 1, -2, 0.5])
    assert grown[0, 0] > 101  # Includes process noise beyond F P F.T.
    assert grown[3, 3] > 1
    validate_covariance(grown)
    assert np.linalg.eigvalsh(grown).min() >= 0


def test_measurement_update_reduces_uncertainty_and_uses_observation_noise() -> None:
    observation = ScenarioEngine().observations_for_tick(0)[0]
    measurement_noise = measurement_covariance(observation)
    assert measurement_noise[0, 0] == observation.position_sigma_km**2
    assert measurement_noise[3, 3] == observation.velocity_sigma_km_s**2
    prior = np.asarray((*observation.measured_state.position_km, *observation.measured_state.velocity_km_s))
    predicted, covariance = predict(prior, measurement_noise, 30)
    later = ScenarioEngine().observations_for_tick(1)[0]
    updated, posterior, nis, residual_position, residual_velocity = update(predicted, covariance, later)
    assert nis <= NIS_GATE_6D
    assert residual_position > 0 and residual_velocity > 0
    assert np.trace(posterior) < np.trace(covariance)
    assert all(isfinite(value) for value in updated)
    validate_covariance(posterior)


def test_lifecycle_outage_increases_uncertainty_then_recovery_confirms() -> None:
    pipeline, wall = make_pipeline()
    first = pipeline.snapshot().tracks[0]
    assert first.status == TrackLifecycle.TENTATIVE
    pipeline.control_link(LinkMode.OUTAGE)
    wall.advance(3)
    stale = pipeline.snapshot().tracks[0]
    assert stale.status == TrackLifecycle.COASTING
    assert stale.data_age_sim_s == 90
    assert stale.position_sigma_km > first.position_sigma_km
    wall.advance(4)
    lost = pipeline.snapshot().tracks[0]
    assert lost.status == TrackLifecycle.LOST
    assert lost.data_age_sim_s == 210
    assert lost.position_sigma_km > stale.position_sigma_km

    pipeline.pause_scenario()
    pipeline.configure(LinkConfig(recovery_rate_per_s=10))
    pipeline.control_link(LinkMode.RECOVERY)
    for _ in range(7):
        wall.advance(1)
        recovered = pipeline.snapshot()
    assert recovered.link.queue_depth == 0
    assert recovered.tracks[0].status == TrackLifecycle.CONFIRMED
    assert recovered.tracks[0].data_age_sim_s == 0
    assert recovered.tracks[0].accepted_count == 8
    assert [entry.observed_at_utc for entry in pipeline.track_history("SAT-01").entries] == sorted(
        entry.observed_at_utc for entry in pipeline.track_history("SAT-01").entries
    )


def test_late_buffered_observations_replay_in_observation_time_order() -> None:
    engine = ScenarioEngine()
    manager = TrackManager({"SAT-01"})
    samples = [engine.observations_for_tick(tick)[0] for tick in range(3)]
    manager.accept(envelope(samples[0], 1))
    manager.accept(envelope(samples[2], 21))
    manager.accept(envelope(samples[1], 11))
    history = manager.history("SAT-01").entries
    assert [entry.sequence_number for entry in history] == [1, 11, 21]
    assert manager.summary("SAT-01", samples[2].observed_at_utc).status == TrackLifecycle.CONFIRMED


def test_tracker_consumes_only_ground_accepted_packets() -> None:
    pipeline, wall = make_pipeline()
    pipeline.configure(LinkConfig(packet_loss_rate=1))
    wall.advance(2)
    lost = pipeline.snapshot()
    assert lost.link.dropped == 20
    assert lost.tracks[0].accepted_count == 1
    assert pipeline.track_metrics().accepted == 10

    pipeline.reset_scenario()
    pipeline.configure(LinkConfig(duplicate_rate=1))
    pipeline.start_scenario()
    wall.advance(1)
    duplicated = pipeline.snapshot()
    assert duplicated.link.duplicates == 10
    assert duplicated.link.delivered == 20
    assert duplicated.tracks[0].accepted_count == 2
    assert pipeline.track_metrics().accepted == 20


def test_nis_gate_records_reason_and_retains_predicted_track() -> None:
    engine = ScenarioEngine()
    manager = TrackManager({"SAT-01"})
    first = engine.observations_for_tick(0)[0]
    manager.accept(envelope(first, 1))
    second = engine.observations_for_tick(1)[0]
    bad = second.model_copy(update={
        "measured_state": StateVector(
            position_km=(1_000_000.0, 1_000_000.0, 1_000_000.0),
            velocity_km_s=(100.0, 100.0, 100.0),
        )
    })
    manager.accept(envelope(bad, 11))
    rejection = manager.rejections("SAT-01").rejections[0]
    assert rejection.reason == "NIS_GATE_EXCEEDED"
    assert rejection.nis is not None and rejection.nis > NIS_GATE_6D
    track = manager.summary("SAT-01", bad.observed_at_utc)
    assert track.accepted_count == 1
    assert track.rejected_count == 1
    assert track.estimated_state.position_km != bad.measured_state.position_km


def test_nonfinite_measurement_and_covariance_are_rejected() -> None:
    engine = ScenarioEngine()
    manager = TrackManager({"SAT-01"})
    first = engine.observations_for_tick(0)[0]
    bad = first.model_copy(update={
        "measured_state": StateVector(position_km=(float("nan"), 0.0, 0.0), velocity_km_s=(0, 0, 0))
    })
    manager.accept(envelope(bad, 1))
    assert manager.summary("SAT-01", first.observed_at_utc) is None
    assert manager.rejections("SAT-01").rejections[0].reason == "NONFINITE_MEASUREMENT"
    with pytest.raises(TrackNumericalError, match="NONFINITE_COVARIANCE"):
        validate_covariance(np.full((6, 6), np.inf))
    with pytest.raises(TrackNumericalError, match="NON_POSITIVE_COVARIANCE"):
        validate_covariance(-np.eye(6))


def test_reset_replays_identical_tracks_and_evaluation_improves_rmse() -> None:
    pipeline, wall = make_pipeline()
    wall.advance(10)
    first = pipeline.snapshot()
    first_history = pipeline.track_history("SAT-01")
    evaluation = pipeline.evaluation()
    assert evaluation.metrics.sample_count == pipeline.track_metrics().accepted
    assert evaluation.metrics.filtered_position_rmse_km < evaluation.metrics.raw_position_rmse_km
    assert len(evaluation.overlays) == 10

    reset = pipeline.reset_scenario()
    assert all(track.accepted_count == 1 and track.rejected_count == 0 for track in reset.tracks)
    assert pipeline.track_metrics().accepted == 10
    assert pipeline.track_rejections("SAT-01").rejections == ()
    pipeline.start_scenario()
    wall.advance(10)
    replay = pipeline.snapshot()
    assert replay.tracks == first.tracks
    assert pipeline.track_history("SAT-01") == first_history
    assert pipeline.evaluation().metrics == evaluation.metrics


def test_tracker_source_has_no_truth_or_simulator_dependency() -> None:
    from pathlib import Path
    import app.tracker as tracker_module

    source = Path(tracker_module.__file__).read_text()
    assert "from .simulation" not in source
    assert "_truth_state" not in source
    pipeline, _ = make_pipeline()
    regular = pipeline.snapshot().model_dump_json()
    assert '"truth_position_km"' not in regular
    assert '"measurement_position_km"' not in regular
    assert '"truth_position_km"' in pipeline.evaluation().model_dump_json()
