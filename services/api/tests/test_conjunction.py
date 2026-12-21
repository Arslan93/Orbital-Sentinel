from datetime import datetime, timedelta, timezone
from math import isfinite
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.communication import MissionPipeline
from app.conjunction import ConjunctionService, analytical_tca, normalized_miss, risk_band
from app.evaluation import TruthEvaluator
from app.main import app
from app.models import (
    ConjunctionConfig,
    ConjunctionDetail,
    ConjunctionHistory,
    ConjunctionList,
    ConjunctionMetrics,
    ConjunctionState,
    EvaluationSnapshot,
    LinkMode,
    ObjectKind,
    RiskBand,
    Scenario,
    SpaceObject,
    StateVector,
    TrackLifecycle,
    TrackSummary,
)
from app.simulation import ScenarioEngine
from app.tracker import predict

EPOCH = datetime(2030, 1, 1, tzinfo=timezone.utc)
OBJECTS = (
    SpaceObject(object_id="SAT", name="Protected", kind=ObjectKind.PROTECTED),
    SpaceObject(object_id="DEB", name="Debris", kind=ObjectKind.DEBRIS),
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


def track(
    object_id: str,
    position: tuple[float, float, float],
    velocity: tuple[float, float, float],
    at: datetime = EPOCH,
    covariance_scale: float = 1.0,
    age: float = 0.0,
) -> TrackSummary:
    covariance = np.eye(6) * covariance_scale
    return TrackSummary(
        object_id=object_id,
        status=TrackLifecycle.CONFIRMED,
        estimated_at_utc=at,
        last_observed_at_utc=at - timedelta(seconds=age),
        estimated_state=StateVector(position_km=position, velocity_km_s=velocity),
        covariance=tuple(tuple(float(value) for value in row) for row in covariance),
        position_sigma_km=covariance_scale**0.5,
        velocity_sigma_km_s=covariance_scale**0.5,
        data_age_sim_s=age,
        accepted_count=3,
        rejected_count=0,
    )


def test_analytical_tca_geometry_and_edge_cases() -> None:
    assert analytical_tca(np.array([10.0, 3, 0]), np.array([-2.0, 0, 0]), 20) == 5
    assert analytical_tca(np.array([10.0, 0, 0]), np.array([1.0, 0, 0]), 20) == 0
    assert analytical_tca(np.array([100.0, 0, 0]), np.array([-1.0, 0, 0]), 10) == 10
    assert analytical_tca(np.array([3.0, 4, 0]), np.zeros(3), 20) == 0
    with pytest.raises(ValueError):
        analytical_tca(np.array([float("nan"), 0, 0]), np.ones(3), 20)


def test_coarse_screen_retains_between_sample_crossing_and_refines_tca() -> None:
    config = ConjunctionConfig(
        horizon_sim_s=20, coarse_step_sim_s=10, screen_distance_km=30,
        medium_guarded_miss_km=20, high_guarded_miss_km=10, critical_guarded_miss_km=5,
    )
    service = ConjunctionService(OBJECTS, config)
    protected = track("SAT", (0, 0, 0), (0, 0, 0))
    debris = track("DEB", (100, 0, 0), (-20, 0, 0))
    event = service.update((protected, debris), EPOCH)[0]
    assert event.seconds_to_tca == 5
    assert event.miss_distance_km == 0
    assert event.band == RiskBand.CRITICAL
    detail = service.detail(event.event_id)
    assert detail.evidence.coarse_min_distance_km == 100
    assert detail.evidence.debris_tca_position_km == (0, 0, 0)
    assert len(detail.evidence.distance_curve) == 61


def test_combined_covariance_normalized_miss_and_singular_safety() -> None:
    config = ConjunctionConfig()
    service = ConjunctionService(OBJECTS, config)
    protected = track("SAT", (0, 0, 0), (0, 0, 0))
    debris = track("DEB", (100, 10, 0), (-1, 0, 0))
    event = service.update((protected, debris), EPOCH)[0]
    combined = np.asarray(service.detail(event.event_id).evidence.combined_position_covariance_km2)
    _, first = predict(
        np.array([0, 0, 0, 0, 0, 0], dtype=float), np.eye(6), 100,
        acceleration_sigma_km_s2=config.forecast_acceleration_sigma_km_s2,
    )
    np.testing.assert_allclose(combined, 2 * first[:3, :3])
    assert np.linalg.eigvalsh(combined).min() >= 0
    assert event.combined_position_sigma_km > 0
    assert event.normalized_miss_distance > 0

    normalized, sigma = normalized_miss(np.array([10.0, 0, 0]), np.zeros((3, 3)))
    assert isfinite(normalized) and normalized > 1000
    assert sigma == 0
    with pytest.raises(ValueError):
        normalized_miss(np.ones(3), -np.eye(3))


def test_configurable_risk_boundaries_and_validation() -> None:
    config = ConjunctionConfig()
    assert risk_band(5, 120, config) == RiskBand.CRITICAL
    assert risk_band(5, 120.001, config) == RiskBand.HIGH
    assert risk_band(15, 330, config) == RiskBand.HIGH
    assert risk_band(15, 330.001, config) == RiskBand.MEDIUM
    assert risk_band(20, 900, config) == RiskBand.MEDIUM
    assert risk_band(20.001, 1, config) == RiskBand.LOW
    with pytest.raises(ValueError):
        ConjunctionConfig(high_guarded_miss_km=40)
    with pytest.raises(ValueError):
        ConjunctionConfig(horizon_sim_s=10, coarse_step_sim_s=30)
    with pytest.raises(ValueError):
        ConjunctionConfig(critical_lead_sim_s=330)


def test_alert_list_orders_severity_then_tca() -> None:
    objects = (*OBJECTS, SpaceObject(object_id="DEB2", name="Debris 2", kind=ObjectKind.DEBRIS))
    service = ConjunctionService(objects)
    protected = track("SAT", (0, 0, 0), (0, 0, 0))
    critical = track("DEB", (100, 1, 0), (-1, 0, 0))
    medium = track("DEB2", (100, 19, 0), (-1, 0, 0))
    service.update((protected, medium, critical), EPOCH)
    events = service.list().events
    assert [event.debris_id for event in events] == ["DEB", "DEB2"]
    assert [event.band for event in events] == [RiskBand.CRITICAL, RiskBand.MEDIUM]


def test_broad_screen_and_metadata_never_force_warning_severity() -> None:
    protected = track("SAT", (0, 0, 0), (0, 0, 0))
    hazardous = SpaceObject(object_id="DEB", name="Styled Hazard", kind=ObjectKind.HAZARDOUS)
    hazardous_service = ConjunctionService((OBJECTS[0], hazardous))
    ordinary_service = ConjunctionService(OBJECTS)
    outside = track("DEB", (100, 31, 0), (-1, 0, 0))
    assert hazardous_service.update((protected, outside), EPOCH) == ()
    assert hazardous_service.metrics().active_events == 0
    assert ordinary_service.update((protected, outside), EPOCH) == ()

    low = track("DEB", (100, 25, 0), (-1, 0, 0))
    assert hazardous_service.update((protected, low), EPOCH)[0].band == RiskBand.LOW
    assert ordinary_service.update((protected, low), EPOCH)[0].band == RiskBand.LOW
    uncertain_low = track("DEB", (100, 25, 0), (-1, 0, 0), covariance_scale=1e6)
    assert hazardous_service.update((protected, uncertain_low), EPOCH)[0].band == RiskBand.LOW
    warning = track("DEB", (100, 19, 0), (-1, 0, 0))
    assert hazardous_service.update((protected, warning), EPOCH)[0].band == RiskBand.MEDIUM
    assert ordinary_service.update((protected, warning), EPOCH)[0].band == RiskBand.MEDIUM


def test_event_dedup_acknowledgement_revisions_clear_and_reopen() -> None:
    service = ConjunctionService(OBJECTS)
    protected = track("SAT", (0, 0, 0), (0, 0, 0))
    critical = track("DEB", (100, 1, 0), (-1, 0, 0))
    first = service.update((protected, critical), EPOCH)[0]
    assert first.state == ConjunctionState.OPEN
    assert first.event_id == "CJT-SAT-DEB"
    assert len(service.history(first.event_id).entries) == 1
    assert service.update((protected, critical), EPOCH)[0] == first
    assert len(service.history(first.event_id).entries) == 1

    later = EPOCH + timedelta(seconds=1)
    monitoring = service.update((protected, critical), later)[0]
    assert monitoring.state == ConjunctionState.MONITORING
    acknowledged = service.acknowledge(first.event_id, later)
    assert acknowledged.summary.state == ConjunctionState.ACKNOWLEDGED
    count = len(service.history(first.event_id).entries)
    assert service.acknowledge(first.event_id, later) == acknowledged
    assert len(service.history(first.event_id).entries) == count

    medium = track("DEB", (100, 19, 0), (-1, 0, 0))
    revised = service.update((protected, medium), later + timedelta(seconds=1))[0]
    assert revised.band == RiskBand.MEDIUM
    assert revised.state == ConjunctionState.ACKNOWLEDGED
    escalated = service.update((protected, critical), later + timedelta(seconds=2))[0]
    assert escalated.band == RiskBand.CRITICAL
    assert escalated.state == ConjunctionState.OPEN
    assert [entry.band for entry in service.history(first.event_id).entries if entry.kind == "BAND_REVISED"] == [
        RiskBand.MEDIUM, RiskBand.CRITICAL
    ]

    distant = track("DEB", (2000, 0, 0), (0, 0, 0))
    assert service.update((protected, distant), later + timedelta(seconds=3)) == ()
    assert service.detail(first.event_id).summary.state == ConjunctionState.CLEARED
    reopened = service.update((protected, critical), later + timedelta(seconds=4))[0]
    assert reopened.event_id == first.event_id
    assert reopened.state == ConjunctionState.OPEN
    assert service.metrics().total_events == 1


def test_passed_state_when_fresh_pair_leaves_screen_after_tca() -> None:
    config = ConjunctionConfig(
        horizon_sim_s=100, coarse_step_sim_s=10, screen_distance_km=100,
        medium_guarded_miss_km=80, high_guarded_miss_km=20,
        critical_guarded_miss_km=5, pass_grace_sim_s=10,
    )
    service = ConjunctionService(OBJECTS, config)
    protected = track("SAT", (0, 0, 0), (0, 0, 0))
    debris = track("DEB", (0, 10, 0), (1, 0, 0))
    first = service.update((protected, debris), EPOCH)[0]
    assert first.seconds_to_tca == 0
    far = track("DEB", (200, 10, 0), (1, 0, 0), EPOCH + timedelta(seconds=200))
    assert service.update((protected, far), EPOCH + timedelta(seconds=200)) == ()
    assert service.detail(first.event_id).summary.state == ConjunctionState.PASSED
    assert service.metrics().passed == 1


def test_seeded_hazardous_pair_outage_revises_band_and_recovery_reduces_uncertainty() -> None:
    pipeline, wall = make_pipeline()
    wall.advance(2)
    detected = pipeline.snapshot().active_conjunctions
    assert len(detected) == 1
    initial = detected[0]
    assert initial.debris_id == "SHARD-09"
    assert initial.band == RiskBand.MEDIUM
    assert initial.state == ConjunctionState.OPEN
    assert initial.first_detection_lead_time_sim_s == pytest.approx(576.5155158888996)
    assert initial.miss_distance_km == pytest.approx(11.632050829473819)
    assert initial.relative_speed_km_s == pytest.approx(0.19917595517418488)

    wall.advance(7)  # 270 simulated seconds: still MEDIUM.
    before_outage = pipeline.snapshot().active_conjunctions[0]
    assert before_outage.band == RiskBand.MEDIUM
    pipeline.control_link(LinkMode.OUTAGE)
    wall.advance(4)  # 390 simulated seconds: the stale track crosses the HIGH lead gate.
    stale = pipeline.snapshot().active_conjunctions[0]
    assert stale.stale
    assert stale.band == RiskBand.HIGH
    assert stale.event_id == initial.event_id
    pipeline.pause_scenario()
    pipeline.control_link(LinkMode.NORMAL)
    recovered = pipeline.snapshot().active_conjunctions[0]
    assert recovered.band == RiskBand.HIGH
    assert not recovered.stale
    assert recovered.combined_position_sigma_km < stale.combined_position_sigma_km
    assert recovered.event_id == initial.event_id
    history = pipeline.conjunction_history(initial.event_id)
    assert [entry.band for entry in history.entries if entry.kind == "BAND_REVISED"] == [RiskBand.HIGH]


def test_seeded_warning_progression_and_prediction_convergence() -> None:
    pipeline, wall = make_pipeline()
    first_by_band: dict[RiskBand, float] = {}
    initial_evaluation = None
    final_evaluation = None
    for elapsed in range(0, 511, 30):
        wall.now = 100 + elapsed / 30
        snapshot = pipeline.snapshot()
        if not snapshot.active_conjunctions:
            assert elapsed < 60
            continue
        event = snapshot.active_conjunctions[0]
        first_by_band.setdefault(event.band, elapsed)
        if elapsed == 60:
            initial_evaluation = pipeline.evaluation().conjunctions.events[0]
        if elapsed == 510:
            final_evaluation = pipeline.evaluation().conjunctions.events[0]
    assert first_by_band == {
        RiskBand.MEDIUM: 60,
        RiskBand.HIGH: 300,
        RiskBand.CRITICAL: 510,
    }
    assert final_evaluation.tca_error_sim_s < initial_evaluation.tca_error_sim_s
    assert final_evaluation.miss_distance_error_km < initial_evaluation.miss_distance_error_km
    assert final_evaluation.tca_error_sim_s == pytest.approx(4.793127)
    assert final_evaluation.miss_distance_error_km == pytest.approx(3.4425280624078844)
    history = pipeline.conjunction_history("CJT-SAT-01-SHARD-09")
    assert [entry.band for entry in history.entries if entry.kind == "BAND_REVISED"] == [
        RiskBand.HIGH, RiskBand.CRITICAL
    ]


def test_continuous_seeded_assessment_does_not_regress_before_true_tca() -> None:
    pipeline, wall = make_pipeline()
    transitions = []
    previous = None
    for elapsed in range(601):
        wall.now = 100 + elapsed / 30
        events = pipeline.snapshot().active_conjunctions
        band = events[0].band if events else None
        if band != previous:
            transitions.append((elapsed, band))
            previous = band
    assert transitions == [
        (60, RiskBand.MEDIUM),
        (300, RiskBand.HIGH),
        (496, RiskBand.CRITICAL),
    ]


def test_deterministic_reset_replays_same_event_id_and_evidence() -> None:
    pipeline, wall = make_pipeline()
    wall.advance(2)
    first = pipeline.snapshot().active_conjunctions[0]
    detail = pipeline.conjunction_detail(first.event_id)
    history = pipeline.conjunction_history(first.event_id)
    pipeline.reset_scenario()
    assert pipeline.conjunction_list().events == ()
    pipeline.start_scenario()
    wall.advance(2)
    replay = pipeline.snapshot().active_conjunctions[0]
    assert replay == first
    assert pipeline.conjunction_detail(first.event_id) == detail
    assert pipeline.conjunction_history(first.event_id) == history


def test_truth_isolation_and_finite_interior_evaluation_metrics() -> None:
    import app.conjunction as module

    source = Path(module.__file__).read_text()
    assert "from .simulation" not in source
    assert "_truth_state" not in source
    pipeline, wall = make_pipeline()
    wall.advance(2)
    regular = pipeline.snapshot().model_dump_json()
    assert "truth_minimum" not in regular
    assert "truth_position" not in regular
    evaluation = pipeline.evaluation().conjunctions.events[0]
    assert evaluation.predicted_detection_lead_time_sim_s == pytest.approx(576.5155158888996)
    assert not evaluation.truth_minimum_at_horizon_boundary
    assert evaluation.truth_minimum_at_utc == EPOCH + timedelta(seconds=600)
    assert evaluation.tca_error_sim_s == pytest.approx(36.515516)
    assert evaluation.truth_minimum_distance_km == pytest.approx(1.0)
    assert evaluation.miss_distance_error_km == pytest.approx(10.632050829473819)
    assert evaluation.truth_detection_lead_time_sim_s == pytest.approx(540)
    for value in (
        evaluation.tca_error_sim_s, evaluation.miss_distance_error_km,
        evaluation.truth_detection_lead_time_sim_s,
    ):
        assert isfinite(value)


def test_evaluation_reports_numeric_errors_for_interior_truth_tca() -> None:
    class LinearTruth:
        scenario = Scenario(
            scenario_id="linear-eval",
            name="Linear Evaluation Fixture",
            seed=1,
            epoch_utc=EPOCH,
            objects=OBJECTS,
        )

        def _truth_state(self, object_id: str, elapsed_sim_seconds: float) -> StateVector:
            if object_id == "SAT":
                return StateVector(position_km=(0, 0, 0), velocity_km_s=(0, 0, 0))
            return StateVector(
                position_km=(100 - elapsed_sim_seconds, 3, 0),
                velocity_km_s=(-1, 0, 0),
            )

    config = ConjunctionConfig(
        horizon_sim_s=200, coarse_step_sim_s=10, screen_distance_km=150,
        medium_guarded_miss_km=100, high_guarded_miss_km=20, critical_guarded_miss_km=5,
    )
    service = ConjunctionService(OBJECTS, config)
    protected = track("SAT", (0, 0, 0), (0, 0, 0))
    debris = track("DEB", (100, 3, 0), (-0.8, 0, 0))
    predicted = service.update((protected, debris), EPOCH)[0]
    result = TruthEvaluator(LinearTruth())._conjunction_evaluation((predicted,), config, type(
        "Clock", (), {"elapsed_sim_seconds": 0.0, "scenario_time_utc": EPOCH}
    )()).events[0]
    assert not result.truth_minimum_at_horizon_boundary
    assert result.tca_error_sim_s == pytest.approx(25, abs=1e-4)
    assert result.miss_distance_error_km == pytest.approx(0, abs=1e-6)
    assert result.truth_detection_lead_time_sim_s == pytest.approx(100, abs=1e-4)


def test_conjunction_api_schema_acknowledge_and_reset() -> None:
    wall = FakeMonotonic()
    with TestClient(app) as client:
        client.headers.update({"Authorization": "Bearer test-only-control-token-for-tests-123456"})
        app.state.pipeline = MissionPipeline(ScenarioEngine(monotonic_source=wall), wall)
        wall.advance(2)
        snapshot = client.get("/api/scenario").json()
        assert len(snapshot["active_conjunctions"]) == 1
        event_id = snapshot["active_conjunctions"][0]["event_id"]
        assert len(ConjunctionList.model_validate(client.get("/api/conjunctions").json()).events) == 1
        detail = ConjunctionDetail.model_validate(client.get(f"/api/conjunctions/{event_id}").json())
        assert detail.summary.event_id == event_id
        assert len(detail.evidence.distance_curve) == 61
        assert ConjunctionHistory.model_validate(
            client.get(f"/api/conjunctions/{event_id}/history").json()
        ).entries[0].kind == "CREATED"
        assert ConjunctionMetrics.model_validate(client.get("/api/conjunctions/metrics").json()).active_events == 1
        public_config = ConjunctionConfig.model_validate(client.get("/api/conjunctions/config").json())
        assert public_config.horizon_sim_s == 900
        assert public_config.screen_distance_km == 30
        assert public_config.high_lead_sim_s == 330
        acknowledged = client.post(f"/api/conjunctions/{event_id}/ack")
        assert acknowledged.status_code == 200
        assert acknowledged.json()["summary"]["state"] == "ACKNOWLEDGED"
        assert client.get("/api/conjunctions/UNKNOWN").status_code == 404
        assert client.get("/api/conjunctions/UNKNOWN/history").status_code == 404
        assert client.post("/api/conjunctions/UNKNOWN/ack").status_code == 404
        assert client.put("/api/conjunctions/config", json={"high_guarded_miss_km": 900}).status_code == 422
        assert client.put("/api/conjunctions/config", json={"critical_lead_sim_s": 330}).status_code == 422
        configured = client.put("/api/conjunctions/config", json={
            "horizon_sim_s": 1200, "high_lead_sim_s": 360,
        })
        assert configured.status_code == 200
        assert configured.json()["active_conjunctions"][0]["event_id"] == event_id
        evaluation = EvaluationSnapshot.model_validate(client.get("/api/evaluation").json())
        assert evaluation.conjunctions.events[0].event_id == event_id
        assert not evaluation.conjunctions.events[0].truth_minimum_at_horizon_boundary
        assert isfinite(evaluation.conjunctions.events[0].tca_error_sim_s)
        assert isfinite(evaluation.conjunctions.events[0].miss_distance_error_km)
        assert client.post("/api/scenario/reset").json()["active_conjunctions"] == []
        assert client.get("/api/conjunctions/metrics").json()["total_events"] == 0
        openapi = client.get("/openapi.json").json()
        for path in (
            "/api/conjunctions", "/api/conjunctions/config", "/api/conjunctions/metrics",
            "/api/conjunctions/{event_id}", "/api/conjunctions/{event_id}/history",
            "/api/conjunctions/{event_id}/ack",
        ):
            assert path in openapi["paths"]
