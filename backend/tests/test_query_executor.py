"""Running queries: result conversion, limits, and errors that are safe to show."""

import logging
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import DBAPIError

from app.database.connection import Database
from app.errors import QueryRejectedError
from app.main import create_app
from app.services.query_executor import QueryExecutor, _translate, to_json_value
from app.services.sql_validator import ValidationResult
from tests.sql_cases import SAME_VALUE_EXPRESSIONS

URL = "/api/query/execute"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, None),
        (True, True),
        ("text", "text"),
        (7, 7),
        (2**53 - 1, 2**53 - 1),
        (2**53 + 1, "9007199254740993"),
        (Decimal("10.50"), 10.5),
        (Decimal("63421.05263157894736842"), 63421.05263157895),
        (Decimal("12345678901234567890.12"), "12345678901234567890.12"),
        (Decimal("NaN"), "NaN"),
        (float("inf"), "inf"),
        ([Decimal("1.5"), None, [2]], [1.5, None, [2]]),
        ({"a": Decimal("1.5")}, {"a": 1.5}),
    ],
)
def test_values_become_json(value, expected):
    result = to_json_value(value)

    assert result == expected
    assert type(result) is type(expected)


@pytest.mark.parametrize(
    "result",
    [
        ValidationResult(is_valid=False),
        # Should never happen, but the executor must not depend on that.
        ValidationResult(is_valid=False, safe_sql="DROP TABLE orders"),
        ValidationResult(is_valid=True, safe_sql=None),
    ],
)
def test_unvalidated_queries_never_reach_the_database(result):
    executor = QueryExecutor(database=None, max_bytes=1000)

    with pytest.raises(QueryRejectedError):
        executor.run(result)


@pytest.mark.parametrize(
    ("sqlstate", "code"),
    [
        ("57014", "query_timeout"),
        ("53200", "query_too_expensive"),
        ("53400", "query_too_expensive"),
        ("54000", "query_too_expensive"),
        ("57P01", "database_unavailable"),
        ("08006", "database_unavailable"),
        ("22012", "query_failed"),
        ("22P02", "query_failed"),
        ("42883", "query_failed"),
    ],
)
def test_database_errors_get_stable_codes(sqlstate, code):
    diag = SimpleNamespace(message_primary="secret detail")
    error = DBAPIError("SELECT 1", None, SimpleNamespace(sqlstate=sqlstate, diag=diag))

    assert _translate(error).code == code


@pytest.mark.parametrize("sqlstate", ["42501", "XX000", None])
def test_unexpected_errors_are_not_described(sqlstate):
    """They go to the general handler, which logs them and returns a fixed message."""
    error = DBAPIError("SELECT 1", None, SimpleNamespace(sqlstate=sqlstate))

    assert _translate(error) is error


def test_offline_database_is_reported(offline_client):
    response = offline_client.post(URL, json={"sql": "SELECT 1"})

    assert (response.status_code, response.json()["code"]) == (503, "database_unavailable")


@pytest.fixture
def execute(online_client):
    return lambda sql: online_client.post(URL, json={"sql": sql})


@pytest.mark.integration
def test_result_shape(execute):
    body = execute("SELECT n, n AS n, n > 1 AS big, 'x' AS t FROM generate_series(1, 2) AS n").json()

    # Two columns may share a name, so rows are lists.
    assert [(c["name"], c["kind"]) for c in body["columns"]] == [
        ("n", "number"),
        ("n", "number"),
        ("big", "boolean"),
        ("t", "text"),
    ]
    assert body["rows"] == [[1, 1, False, "x"], [2, 2, True, "x"]]
    assert body["row_count"] == 2
    assert body["execution_ms"] > 0
    assert body["sql"].endswith("LIMIT 500")
    assert body["explanation"]


@pytest.mark.integration
def test_dates_and_intervals_keep_their_meaning(execute):
    body = execute(
        "SELECT AGE(DATE '2025-03-01', DATE '2023-12-31') AS a, DATE '2025-01-31' AS b,"
        " CAST('infinity' AS date) AS c"
    ).json()

    # Python would turn the first into 426 days and fail on the last.
    assert body["rows"] == [["1 year 2 mons 1 day", "2025-01-31", "infinity"]]
    assert [c["kind"] for c in body["columns"]] == ["text", "date", "date"]


@pytest.mark.integration
def test_no_rows_and_one_empty_row_are_different(execute):
    empty = execute("SELECT id, email FROM customers").json()
    null = execute("SELECT NULL AS a").json()

    assert (empty["rows"], [c["name"] for c in empty["columns"]]) == ([], ["id", "email"])
    assert null["rows"] == [[None]]


@pytest.mark.integration
def test_rows_stay_sorted(execute):
    rows = execute("SELECT n FROM generate_series(1, 400) AS n ORDER BY n % 7 DESC, n").json()["rows"]

    assert rows == [[n] for n in sorted(range(1, 401), key=lambda n: (-(n % 7), n))]


@pytest.mark.integration
@pytest.mark.parametrize(
    ("sql", "rows", "more"),
    [
        ("SELECT n FROM generate_series(1, 499) AS n", 499, False),
        ("SELECT n FROM generate_series(1, 501) AS n", 500, True),
        # The user asked for 5, so nothing is missing.
        ("SELECT n FROM generate_series(1, 501) AS n LIMIT 5", 5, False),
    ],
)
def test_capped_results_say_so(execute, sql, rows, more):
    body = execute(sql).json()

    assert (body["row_count"], body["may_have_more_rows"]) == (rows, more)


@pytest.mark.integration
def test_rewriting_does_not_change_values(execute, online_settings):
    """The original SQL goes straight to PostgreSQL. The other takes the normal route."""
    database = Database(online_settings)
    changed = []
    with database.connect().execution_options(no_parameters=True) as connection:
        for expression in SAME_VALUE_EXPRESSIONS:
            sql = f"SELECT {expression} AS v"
            original = to_json_value(connection.exec_driver_sql(sql).scalar_one())
            body = execute(sql).json()
            if body.get("rows") != [[original]]:
                changed.append((expression, original, body.get("rows", body)))
    database.close()

    assert changed == []


@pytest.mark.integration
def test_percent_and_colon_are_not_placeholders(execute):
    body = execute("SELECT 'a%b:c' LIKE '%b:c' AS a, 7 % 4 AS b, '%s :x' AS c").json()

    assert body["rows"] == [[True, 3, "%s :x"]]


@pytest.mark.integration
def test_huge_values_are_not_returned(online_settings):
    """One row of about 1.3 MB. A row limit alone would let it through."""
    sql = "SELECT STRING_AGG(n::text, ',') AS a FROM generate_series(1, 200000) AS n"
    for limit, status in [(1_000_000, 422), (2_000_000, 200)]:
        settings = online_settings.model_copy(update={"max_result_bytes": limit})
        with TestClient(create_app(settings)) as client:
            response = client.post(URL, json={"sql": sql})
        assert response.status_code == status
        if status == 422:
            assert response.json()["code"] == "result_too_large"


@pytest.mark.integration
def test_slow_queries_are_stopped_and_the_app_recovers(online_settings):
    settings = online_settings.model_copy(update={"query_timeout_seconds": 1})
    series = ", ".join(f"generate_series(1, 10000) AS s{i}" for i in range(3))
    with TestClient(create_app(settings)) as client:
        slow = client.post(URL, json={"sql": f"SELECT COUNT(*) FROM {series}"})
        after = client.post(URL, json={"sql": "SELECT 1 AS a"})

    assert (slow.status_code, slow.json()["code"]) == (504, "query_timeout")
    assert after.json()["rows"] == [[1]]


@pytest.mark.integration
def test_errors_do_not_quote_stored_data(execute, caplog):
    with caplog.at_level(logging.DEBUG, logger="app"):
        response = execute("SELECT v::int FROM (VALUES ('Asha Rao')) AS t(v)")

    assert (response.status_code, response.json()["code"]) == (422, "query_failed")
    assert "Asha" not in response.text
    assert "Asha" not in caplog.text


@pytest.mark.integration
def test_errors_about_the_query_are_explained(execute):
    response = execute("SELECT id FROM customers WHERE email > 5")

    assert response.status_code == 422
    assert "operator does not exist" in response.json()["detail"]
    assert "HINT" not in response.text


@pytest.mark.integration
def test_rejected_sql_is_not_run(execute):
    response = execute("DELETE FROM customers")

    assert (response.status_code, response.json()["code"]) == (422, "query_rejected")
    assert "Only SELECT queries are allowed" in response.json()["detail"]
