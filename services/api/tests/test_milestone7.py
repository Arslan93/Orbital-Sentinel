"""Deployment settings, stress preset and precise link-age contracts."""

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app.communication import MissionPipeline
from app.main import app
from app.models import LinkConfig, LinkMode
from app.settings import Settings
from app.simulation import ScenarioEngine


class Wall:
    now = 100.0

    def __call__(self) -> float:
        return self.now


def test_settings_validate_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SCENARIO_OBJECT_COUNT", "50")
    monkeypatch.setenv("SCENARIO_TIME_SCALE", "60")
    monkeypatch.setenv("EVALUATION_MODE", "false")
    monkeypatch.setenv("CORS_ORIGINS", "https://mission.example,https://backup.example")
    settings = Settings.from_env()
    assert (settings.object_count, settings.time_scale, settings.evaluation_enabled) == (50, 60, False)
    assert settings.cors_origins == ("https://mission.example", "https://backup.example")
    monkeypatch.setenv("SCENARIO_OBJECT_COUNT", "11")
    with pytest.raises(ValueError, match="10 or 50"):
        Settings.from_env()


def test_fifty_object_preset_preserves_calibrated_pair_and_reset() -> None:
    wall = Wall()
    mission = MissionPipeline(ScenarioEngine(monotonic_source=wall, object_count=50), wall)
    first = mission.snapshot()
    assert len(first.scenario.objects) == len(first.observations) == len(first.tracks) == 50
    assert first.scenario.objects[0].object_id == "SAT-01"
    assert first.scenario.objects[-1].object_id == "SHARD-09"
    assert len({item.object_id for item in first.scenario.objects}) == 50
    wall.now += 2
    assert mission.snapshot().link.generated == 150
    reset = mission.reset_scenario()
    assert reset == mission.reset_scenario()
    assert reset.link.generated == reset.link.delivered == 50
    engine = mission.engine
    protected = engine._truth_state("SAT-01", 600)
    shard = engine._truth_state("SHARD-09", 600)
    assert shard.position_km[0] - protected.position_km[0] == pytest.approx(0)
    assert shard.position_km[1] - protected.position_km[1] == pytest.approx(1)


def test_presenter_stop_pins_clock_before_ground_ingestion() -> None:
    wall = Wall()
    mission = MissionPipeline(ScenarioEngine(monotonic_source=wall), wall)
    mission.reset_scenario()
    mission.start_scenario(570)
    wall.now += 19.3
    held = mission.snapshot()
    assert held.clock.elapsed_sim_seconds == 570
    assert not held.clock.running
    assert held.clock.scenario_time_utc.isoformat() == "2030-01-01T00:09:30+00:00"
    assert held.link.last_contact_utc <= held.clock.scenario_time_utc
    assert mission.snapshot() == held
    with pytest.raises(ValueError, match="future"):
        mission.start_scenario(500)


def test_transport_recovery_and_outage_ages_are_separate() -> None:
    wall = Wall()
    mission = MissionPipeline(ScenarioEngine(monotonic_source=wall), wall)
    mission.configure(LinkConfig(latency_ms=100))
    wall.now += 1
    mission.snapshot()
    wall.now += .1
    mission.snapshot()
    metrics = mission.mission_evidence().communication
    assert metrics.transport_p95_ms == pytest.approx(100, abs=.001)
    assert metrics.delay_p95_ms == pytest.approx(100, abs=.001)
    assert metrics.recovery_age_p50_ms is None
    mission.control_link(LinkMode.OUTAGE)
    wall.now += 2
    mission.snapshot()
    mission.control_link(LinkMode.RECOVERY)
    wall.now += 1
    mission.snapshot()
    wall.now += .1
    mission.snapshot()
    metrics = mission.mission_evidence().communication
    assert metrics.last_outage_duration_s == pytest.approx(2)
    assert metrics.recovery_age_p50_ms is not None
    assert metrics.recovery_age_p50_ms >= metrics.transport_p50_ms


def test_health_readiness_structured_errors_and_evaluation_guard() -> None:
    original = app.state.settings
    app.state.settings = replace(original, evaluation_enabled=False)
    try:
        with TestClient(app) as client:
            client.headers.update({"Authorization": "Bearer test-only-control-token-for-tests-123456"})
            assert client.get("/healthz").json() == {"status": "ok"}
            assert client.get("/readyz").json() == {"status": "ready"}
            forbidden = client.get("/api/evaluation")
            assert forbidden.status_code == 403
            assert forbidden.json()["error"]["code"] == "EVALUATION_DISABLED"
            assert "evaluation" not in client.get("/api/mission/evidence").json()
            assert client.get("/api/mission/evidence?include_evaluation=true").status_code == 403
            invalid = client.post("/api/link/control", json={"mode": "bad"})
            assert invalid.status_code == 422
            assert invalid.json()["error"]["code"] == "VALIDATION_ERROR"
            assert client.get("/api/sizes/not-a-debris").json()["error"]["code"] == "NOT_FOUND"
    finally:
        app.state.settings = original
