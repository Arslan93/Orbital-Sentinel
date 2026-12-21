from datetime import datetime, timezone
from math import isfinite, sqrt
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.communication import MissionPipeline
from app.main import app
from app.models import BrightnessEvidence, LinkMode, ObservationEnvelope
from app.simulation import ScenarioEngine
from app.size import OPTICAL_SCALE, SizeEstimator, invert_signal


class FakeMonotonic:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def pipeline() -> tuple[MissionPipeline, FakeMonotonic]:
    wall = FakeMonotonic()
    return MissionPipeline(ScenarioEngine(monotonic_source=wall), wall), wall


def test_optical_inversion_and_conservative_uncertainty_bounds() -> None:
    diameter, reflectivity, distance = 0.8, 0.35, 120.0
    signal = OPTICAL_SCALE * reflectivity * diameter**2 / distance**2
    evidence = BrightnessEvidence(
        signal=signal, signal_sigma=signal * 0.08,
        measured_range_km=distance, range_sigma_km=0.25,
    )
    lower, upper = invert_signal(evidence)
    assert lower < diameter < upper
    assert lower == pytest.approx(sqrt((signal - 2 * signal * .08) * (distance - .5)**2 / (OPTICAL_SCALE * .8)))
    assert upper == pytest.approx(sqrt((signal + 2 * signal * .08) * (distance + .5)**2 / (OPTICAL_SCALE * .2)))
    for invalid in (
        {"signal": float("nan")}, {"signal": -1},
        {"signal_sigma": 0}, {"measured_range_km": 0},
    ):
        with pytest.raises(ValidationError):
            BrightnessEvidence.model_validate({**evidence.model_dump(), **invalid})
    with pytest.raises(ValueError):
        invert_signal(BrightnessEvidence.model_construct(
            signal=float("inf"), signal_sigma=1, measured_range_km=1, range_sigma_km=1,
        ))


def test_optical_noise_is_seeded_and_truth_is_not_on_the_observation() -> None:
    first = ScenarioEngine(seed=2402).observations_for_tick(2)[-1]
    replay = ScenarioEngine(seed=2402).observations_for_tick(2)[-1]
    different = ScenarioEngine(seed=2403).observations_for_tick(2)[-1]
    assert first.brightness == replay.brightness
    assert first.brightness != different.brightness
    serialized = first.model_dump_json()
    assert "true_diameter" not in serialized and "true_reflectivity" not in serialized


def test_deterministic_median_combination_rejects_one_extreme_interval() -> None:
    engine = ScenarioEngine()
    estimator = SizeEstimator({"SHARD-09"})
    for index in range(5):
        observation = engine.observations_for_tick(index)[-1]
        estimator.accept(ObservationEnvelope(
            observation_id=f"silent-shard:SHARD-09:{index + 1}",
            sequence_number=index + 1, observation=observation,
        ))
    before = estimator.summary("SHARD-09", datetime(2030, 1, 1, 0, 2, tzinfo=timezone.utc))
    extreme = engine.observations_for_tick(5)[-1].model_copy(update={
        "brightness": BrightnessEvidence(
            signal=1e6, signal_sigma=1, measured_range_km=1, range_sigma_km=.25,
        )
    })
    estimator.accept(ObservationEnvelope(
        observation_id="silent-shard:SHARD-09:6", sequence_number=6, observation=extreme,
    ))
    after = estimator.summary("SHARD-09", datetime(2030, 1, 1, 0, 3, tzinfo=timezone.utc))
    assert after.evidence_count == before.evidence_count + 1
    assert after.diameter_max_m < before.diameter_max_m * 2
    assert after.diameter_min_m < before.diameter_min_m * 2
    assert after.diameter_min_m <= 0.8 <= after.diameter_max_m


def test_size_evidence_waits_for_delivery_covers_truth_and_replays() -> None:
    mission, wall = pipeline()
    wall.advance(2)
    first = next(item for item in mission.snapshot().size_estimates if item.object_id == "SHARD-09")
    assert first.evidence_count == 3
    assert first.diameter_min_m == pytest.approx(.5002324759595067)
    assert first.diameter_max_m == pytest.approx(1.1764270700204056)
    evaluation = mission.evaluation().sizes
    shard = next(item for item in evaluation.entries if item.object_id == "SHARD-09")
    assert shard.true_diameter_m == .8 and shard.true_reflectivity == .35
    assert shard.covered and shard.interval_width_m == pytest.approx(first.interval_width_m)
    assert evaluation.coverage_fraction == 1.0

    mission.control_link(LinkMode.OUTAGE)
    wall.advance(3)
    stale = next(item for item in mission.snapshot().size_estimates if item.object_id == "SHARD-09")
    assert stale.evidence_count == first.evidence_count
    assert stale.stale
    assert mission.snapshot().link.queue_depth > 0
    mission.pause_scenario()
    mission.control_link(LinkMode.NORMAL)
    recovered = next(item for item in mission.snapshot().size_estimates if item.object_id == "SHARD-09")
    assert recovered.evidence_count > first.evidence_count
    assert not recovered.stale
    mission.reset_scenario()
    mission.start_scenario()
    wall.advance(2)
    assert next(item for item in mission.snapshot().size_estimates if item.object_id == "SHARD-09") == first


def test_communication_distribution_queue_recovery_and_tracking_summary() -> None:
    mission, wall = pipeline()
    for elapsed in range(30, 271, 30):
        wall.now = 100 + elapsed / 30
        mission.snapshot()
    mission.control_link(LinkMode.OUTAGE)
    for elapsed in range(300, 391, 30):
        wall.now = 100 + elapsed / 30
        mission.snapshot()
    assert mission.snapshot().link.queue_depth == 40
    mission.pause_scenario()
    mission.control_link(LinkMode.RECOVERY)
    wall.advance(1)
    assert mission.snapshot().link.queue_depth == 20
    wall.advance(1)
    assert mission.snapshot().link.queue_depth == 0
    evidence = mission.mission_evidence(include_evaluation=True)
    comm = evidence.communication
    assert comm.delay_count == comm.delivered == 140
    # Precise wall age includes the two seconds spent draining while the scenario clock is paused.
    assert comm.delay_mean_ms == pytest.approx(857.1428571428571)
    assert comm.delay_p50_ms == 0
    assert comm.delay_p95_ms == 4000
    assert comm.transport_p50_ms == 0  # zero-latency emulator baseline, not physical link latency
    assert comm.recovery_age_p50_ms == 3000
    assert comm.last_outage_duration_s == 4
    assert comm.peak_queue_depth == 40
    assert comm.last_recovery_duration_s == 2
    assert evidence.uncertainty_history
    assert all(isfinite(point.position_sigma_km) for point in evidence.uncertainty_history)
    assert evidence.evaluation.metrics.raw_position_rmse_km > evidence.evaluation.metrics.filtered_position_rmse_km
    assert evidence.evaluation.conjunctions.events[0].tca_error_sim_s is not None


def test_api_exports_and_default_report_exclude_truth() -> None:
    wall = FakeMonotonic()
    with TestClient(app) as client:
        client.headers.update({"Authorization": "Bearer test-only-control-token-for-tests-123456"})
        app.state.pipeline = MissionPipeline(ScenarioEngine(monotonic_source=wall), wall)
        wall.advance(2)
        snapshot = client.get("/api/scenario").json()
        event_id = snapshot["active_conjunctions"][0]["event_id"]
        assert len(snapshot["size_estimates"]) == 9
        assert snapshot["observations"][0]["brightness"] is None
        assert snapshot["observations"][-1]["brightness"]["signal"] > 0
        assert client.get("/api/sizes").json()["estimates"][-1]["object_id"] == "SHARD-09"
        assert client.get("/api/sizes/SHARD-09").json()["evidence_count"] == 3
        assert client.get("/api/sizes/SAT-01").status_code == 404
        detail = client.get(f"/api/conjunctions/{event_id}").json()
        assert detail["size_estimate"]["object_id"] == "SHARD-09"
        mission = client.get("/api/mission/evidence").json()
        assert "evaluation" not in mission
        assert mission["communication"]["delay_p95_ms"] is not None
        assert mission["uncertainty_history"]
        evaluated = client.get("/api/mission/evidence?include_evaluation=true").json()
        assert evaluated["evaluation"]["sizes"]["coverage_fraction"] == 1.0
        incident = client.get(f"/api/incidents/{event_id}/evidence.json")
        assert incident.status_code == 200
        assert "evaluation" not in incident.json()["mission"]
        for forbidden in ("true_diameter_m", "true_reflectivity", "truth_minimum", "_truth_photometry"):
            assert forbidden not in incident.text
        evaluated_incident = client.get(f"/api/incidents/{event_id}/evidence.json?include_evaluation=true").json()
        assert evaluated_incident["mission"]["evaluation"]["sizes"]["entries"]
        report = client.get(f"/api/incidents/{event_id}/report")
        assert report.status_code == 200 and "@media print" in report.text
        for section in ("Prediction", "Debris size evidence", "Communication and tracking", "Demonstration thresholds", "Revision history"):
            assert section in report.text
        assert "Evaluation only" not in report.text
        assert "true_diameter" not in report.text
        assert "Evaluation only" in client.get(f"/api/incidents/{event_id}/report?include_evaluation=true").text
        csv = client.get("/api/mission/metrics.csv")
        assert csv.status_code == 200 and csv.headers["content-type"].startswith("text/csv")
        assert csv.text.startswith("metric,value,unit")
        assert "communication_delay_p95" in csv.text
        assert "evaluation_raw_rmse" not in csv.text
        assert "evaluation_raw_rmse" in client.get("/api/mission/metrics.csv?include_evaluation=true").text
        for path in ("/api/mission/evidence", "/api/mission/metrics.csv", "/api/sizes",
                     "/api/sizes/{object_id}", "/api/incidents/{event_id}/report",
                     "/api/incidents/{event_id}/evidence.json"):
            assert path in client.get("/openapi.json").json()["paths"]
        assert client.get("/api/incidents/UNKNOWN/report").status_code == 404
        client.post("/api/scenario/reset")
        assert client.get("/api/mission/evidence").json()["communication"]["peak_queue_depth"] == 0
    source = Path(__import__("app.size", fromlist=["x"]).__file__).read_text()
    assert "simulation" not in source and "_truth_photometry" not in source
