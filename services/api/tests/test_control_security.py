"""All state-changing routes require an operator bearer token."""

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.settings import Settings


def test_every_control_route_rejects_missing_and_invalid_tokens() -> None:
    routes = [
        ("post", "/api/scenario/start", None),
        ("post", "/api/scenario/pause", None),
        ("post", "/api/scenario/reset", None),
        ("post", "/api/link/control", {"mode": "outage"}),
        ("put", "/api/link/config", {"max_queue_size": 40}),
        ("put", "/api/conjunctions/config", {}),
        ("post", "/api/conjunctions/unknown/ack", None),
    ]
    with TestClient(app) as client:
        for method, path, payload in routes:
            call = getattr(client, method)
            for authorization in (None, "Bearer wrong", "Basic anything"):
                headers = {"Authorization": authorization} if authorization else {}
                response = call(path, json=payload, headers=headers)
                assert response.status_code == 401, (method, path, response.text)
                assert response.json()["error"]["code"] == "CONTROL_UNAUTHORIZED"
                assert response.headers["www-authenticate"] == "Bearer"
        assert client.get("/api/scenario").status_code == 200
        assert client.get("/healthz").status_code == 200


def test_valid_token_works_and_unconfigured_backend_fails_closed() -> None:
    with TestClient(app) as client:
        response = client.post("/api/scenario/reset", headers={
            "Authorization": "Bearer test-only-control-token-for-tests-123456",
        })
        assert response.status_code == 200
        assert response.json()["clock"]["elapsed_sim_seconds"] == 0
        original = app.state.settings
        try:
            app.state.settings = replace(original, demo_control_token="")
            blocked = client.post("/api/scenario/reset")
            assert blocked.status_code == 503
            assert blocked.json()["error"]["code"] == "SERVICE_UNAVAILABLE"
        finally:
            app.state.settings = original


def test_icons_are_available_on_api_host() -> None:
    with TestClient(app) as client:
        assert client.get("/icon.svg").status_code == 200
        assert client.get("/favicon.ico").status_code == 200


def test_release_configuration_rejects_placeholder_and_multiple_replicas(monkeypatch) -> None:
    monkeypatch.setenv("DEMO_CONTROL_TOKEN", "replace-with-a-new-random-32-byte-hex-value")
    with pytest.raises(ValueError, match="DEMO_CONTROL_TOKEN"):
        Settings.from_env()
    monkeypatch.setenv("DEMO_CONTROL_TOKEN", "test-only-control-token-for-tests-123456")
    monkeypatch.setenv("API_REPLICA_COUNT", "2")
    with pytest.raises(ValueError, match="API_REPLICA_COUNT"):
        Settings.from_env()
    monkeypatch.setenv("API_REPLICA_COUNT", "1")
    monkeypatch.setenv("ENABLE_EVALUATION_MODE", "false")
    assert Settings.from_env().evaluation_enabled is False
