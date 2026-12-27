"""Database endpoints against a real PostgreSQL server."""

import pytest
from sqlalchemy import text

pytestmark = pytest.mark.integration


def table_names(response) -> list[str]:
    assert response.status_code == 200
    return [table["name"] for table in response.json()["tables"]]


def test_status_reports_connected(online_client):
    body = online_client.get("/api/database/status").json()

    assert body["connected"] is True
    assert body["database"] == "company_test_db"
    assert body["server_version"].startswith("17")


def test_schema_response(online_client, online_settings):
    response = online_client.get("/api/database/schema")

    assert table_names(response) == ["customers", "order_lines", "orders", "shipments"]
    assert "it_shop.orders.customer_id -> it_shop.customers.id" in response.json()["relationships"]
    assert online_settings.target_db_password.get_secret_value() not in response.text


@pytest.mark.parametrize(
    ("method", "path"),
    [("GET", "/api/database/schema?refresh=true"), ("POST", "/api/database/connect")],
)
def test_schema_changes_appear_after_reload(online_client, test_owner_engine, method, path):
    assert "late_arrival" not in table_names(online_client.get("/api/database/schema"))
    try:
        with test_owner_engine.begin() as connection:
            connection.execute(text("CREATE TABLE it_shop.late_arrival (id integer)"))
            connection.execute(text("GRANT SELECT ON it_shop.late_arrival TO nl2sql_reader"))

        # Served from the cache, so the new table is not visible yet.
        assert "late_arrival" not in table_names(online_client.get("/api/database/schema"))

        assert online_client.request(method, path).status_code == 200
        assert "late_arrival" in table_names(online_client.get("/api/database/schema"))
    finally:
        with test_owner_engine.begin() as connection:
            connection.execute(text("DROP TABLE IF EXISTS it_shop.late_arrival"))
