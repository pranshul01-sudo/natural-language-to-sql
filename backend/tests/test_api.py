"""API tests. TestClient calls the app in-process, so no server is needed."""

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.main import create_app
from app.version import __version__


@pytest.fixture
def client():
    """A client whose settings ignore the developer's .env file."""
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None, app_name="Test App", app_env="test"
    )
    with TestClient(app) as test_client:
        yield test_client


def test_health_returns_ok(client):
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "app_name": "Test App",
        "version": __version__,
        "environment": "test",
    }


def test_health_rejects_other_methods(client):
    assert client.post("/api/health").status_code == 405


def test_unknown_route_returns_json_404(client):
    response = client.get("/api/does-not-exist")

    assert response.status_code == 404
    assert response.json() == {"detail": "Not Found"}
