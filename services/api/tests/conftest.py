"""Use a conspicuously fake token for authenticated API contract tests."""

from dataclasses import replace

import pytest

from app.main import app


@pytest.fixture(autouse=True)
def configured_control_token():
    original = app.state.settings
    app.state.settings = replace(original, demo_control_token="test-only-control-token-for-tests-123456")
    yield
    app.state.settings = original
