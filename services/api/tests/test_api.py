from datetime import timedelta

from fastapi.testclient import TestClient

from app.communication import MissionPipeline
from app.main import app
from app.models import EvaluationSnapshot, ScenarioSnapshot, TrackHistory, TrackMetrics, TrackRejectionList
from app.simulation import ScenarioEngine


def test_scenario_api_schema_and_legacy_observation_contract() -> None:
    with TestClient(app) as client:
        client.headers.update({"Authorization": "Bearer test-only-control-token-for-tests-123456"})
        response = client.get("/api/scenario")
        assert response.status_code == 200
        snapshot = ScenarioSnapshot.model_validate(response.json())
        assert len(snapshot.scenario.objects) == len(snapshot.observations) == 10
        assert len(snapshot.tracks) == 10
        assert {observation.object_id for observation in snapshot.observations} == {
            obj.object_id for obj in snapshot.scenario.objects
        }
        assert snapshot.clock.speed == 30.0
        assert snapshot.clock.scenario_time_utc.utcoffset() == timedelta(0)

        paused = ScenarioSnapshot.model_validate(client.post("/api/scenario/pause").json())
        assert not paused.clock.running
        assert client.get("/api/scenario").json() == paused.model_dump(mode="json")

        reset = ScenarioSnapshot.model_validate(client.post("/api/scenario/reset").json())
        assert not reset.clock.running
        assert reset.clock.elapsed_sim_seconds == 0
        assert client.post("/api/scenario/reset").json() == reset.model_dump(mode="json")

        legacy_response = client.get("/api/observation")
        assert legacy_response.status_code == 200
        legacy = legacy_response.json()
        assert set(legacy) == {"object_id", "sample_id", "observed_at", "position_km", "noise_sigma_km"}
        assert legacy["object_id"] == "SAT-01"
        assert legacy["position_km"] == list(reset.observations[0].measured_state.position_km)
        assert legacy["observed_at"].endswith("Z")

        started = ScenarioSnapshot.model_validate(client.post("/api/scenario/start").json())
        assert started.clock.running

        openapi = client.get("/openapi.json").json()
        assert "get" in openapi["paths"]["/api/scenario"]
        for action in ("start", "pause", "reset"):
            assert "post" in openapi["paths"][f"/api/scenario/{action}"]
        assert openapi["components"]["schemas"]["StateVector"]["properties"].keys() >= {
            "position_km", "velocity_km_s"
        }

        for payload in (response.text, legacy_response.text, reset.model_dump_json()):
            for private_key in ('"truth"', '"initial_state"', '"radius_km"', '"ascending_node_rad"'):
                assert private_key not in payload


def test_link_status_events_config_and_ground_only_api_during_outage() -> None:
    class FakeMonotonic:
        now = 100.0

        def __call__(self) -> float:
            return self.now

        def advance(self, seconds: float) -> None:
            self.now += seconds

    wall = FakeMonotonic()
    with TestClient(app) as client:
        client.headers.update({"Authorization": "Bearer test-only-control-token-for-tests-123456"})
        app.state.pipeline = MissionPipeline(ScenarioEngine(monotonic_source=wall), wall)
        initial = ScenarioSnapshot.model_validate(client.get("/api/scenario").json())
        assert initial.link.delivered == 10
        assert initial.link.queue_depth == 0

        outage = client.post("/api/link/control", json={"mode": "outage"})
        assert outage.status_code == 200
        wall.advance(2)
        stale = ScenarioSnapshot.model_validate(client.get("/api/scenario").json())
        assert stale.link.state.value == "DOWN"
        assert stale.link.queue_depth == 20
        assert stale.link.data_age_sim_s == 60
        assert stale.observations == initial.observations

        # The legacy route also reads the frozen ground copy, never the new simulator tick.
        legacy = client.get("/api/observation").json()
        assert legacy["sample_id"] == 1
        assert legacy["position_km"] == list(initial.observations[0].measured_state.position_km)
        assert client.get("/api/link/status").json()["state"] == "DOWN"
        events = client.get("/api/link/events").json()["events"]
        assert {event["kind"] for event in events} >= {"STATE_CHANGED", "BUFFERED"}

        configured = client.put("/api/link/config", json={"max_queue_size": 40})
        assert configured.status_code == 200
        assert configured.json()["config"]["max_queue_size"] == 40
        assert client.put("/api/link/config", json={"packet_loss_rate": 1.2}).status_code == 422
        assert client.post("/api/link/control", json={"mode": "unknown"}).status_code == 422

        openapi = client.get("/openapi.json").json()
        assert "get" in openapi["paths"]["/api/link/status"]
        assert "get" in openapi["paths"]["/api/link/events"]
        assert "post" in openapi["paths"]["/api/link/control"]
        assert "put" in openapi["paths"]["/api/link/config"]


def test_track_and_evaluation_api_schema_and_truth_boundary() -> None:
    with TestClient(app) as client:
        client.headers.update({"Authorization": "Bearer test-only-control-token-for-tests-123456"})
        scenario_response = client.get("/api/scenario")
        scenario = ScenarioSnapshot.model_validate(scenario_response.json())
        assert len(scenario.tracks) == 10
        assert all(len(track.covariance) == 6 and all(len(row) == 6 for row in track.covariance) for track in scenario.tracks)
        assert all(track.accepted_count >= 1 for track in scenario.tracks)
        assert '"truth_position_km"' not in scenario_response.text

        history = TrackHistory.model_validate(client.get("/api/tracks/SAT-01/history").json())
        assert history.object_id == "SAT-01"
        assert history.entries[0].observation_id == "silent-shard:SAT-01:1"
        rejections = TrackRejectionList.model_validate(client.get("/api/tracks/SAT-01/rejections").json())
        assert rejections.rejections == ()
        metrics = TrackMetrics.model_validate(client.get("/api/tracks/metrics").json())
        assert metrics.total_tracks == 10
        assert metrics.accepted >= 10
        assert client.get("/api/tracks/UNKNOWN/history").status_code == 404
        assert client.get("/api/tracks/UNKNOWN/rejections").status_code == 404

        evaluation_response = client.get("/api/evaluation")
        evaluation = EvaluationSnapshot.model_validate(evaluation_response.json())
        assert evaluation.metrics.sample_count >= 10
        assert len(evaluation.overlays) == 10
        assert '"truth_position_km"' in evaluation_response.text
        openapi = client.get("/openapi.json").json()
        for path in (
            "/api/tracks/metrics",
            "/api/tracks/{object_id}/history",
            "/api/tracks/{object_id}/rejections",
            "/api/evaluation",
        ):
            assert "get" in openapi["paths"][path]
