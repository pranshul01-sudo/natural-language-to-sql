"""API tests that do not need PostgreSQL, including how the API behaves without it."""

from fastapi.testclient import TestClient
from sqlalchemy.exc import ProgrammingError

from app.database.schema_cache import SchemaCache
from app.main import create_app
from app.version import __version__


def test_health_is_ok_even_when_the_database_is_down(offline_client):
    response = offline_client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "app_name": "Test App",
        "version": __version__,
        "environment": "test",
    }


def test_health_rejects_other_methods(offline_client):
    assert offline_client.post("/api/health").status_code == 405


def test_unknown_route_returns_json_404(offline_client):
    response = offline_client.get("/api/does-not-exist")

    assert response.status_code == 404
    assert response.json() == {"detail": "Not Found"}


def test_status_reports_offline_without_failing(offline_client):
    response = offline_client.get("/api/database/status")

    assert response.status_code == 200
    body = response.json()
    assert body["connected"] is False
    assert body["database"] == "missing_db"
    assert "Could not connect" in body["message"]
    assert "hunter2-secret" not in response.text


def test_schema_returns_safe_503_when_offline(offline_client):
    response = offline_client.get("/api/database/schema")

    assert response.status_code == 503
    assert response.json()["code"] == "database_unavailable"
    for private_detail in ("hunter2-secret", "someone", "127.0.0.1", "Traceback"):
        assert private_detail not in response.text


def test_connect_returns_503_when_offline(offline_client):
    response = offline_client.post("/api/database/connect")

    assert response.status_code == 503
    assert response.json()["code"] == "database_unavailable"


def test_unexpected_database_errors_hide_the_sql(offline_settings):
    def fail():
        raise ProgrammingError("SELECT secret_column FROM vault", {}, Exception("boom"))

    app = create_app(offline_settings)
    app.state.schema_cache = SchemaCache(fail, ttl_seconds=60)
    with TestClient(app) as client:
        response = client.get("/api/database/schema")

    assert response.status_code == 500
    assert response.json() == {
        "detail": "The database reported an error.",
        "code": "database_error",
    }
