"""The validator. Unit tests need no database; the last ones run accepted SQL for real."""

import time

import pytest

from app.database.connection import Database
from app.services.sql_validator import MAX_SQL_LENGTH, SqlValidator
from tests.sql_cases import ACCEPTED, FORBIDDEN_EXPRESSIONS, POSITIONS, REJECTED


@pytest.fixture
def validate(company_schema):
    validator = SqlValidator(max_rows=500)
    return lambda sql: validator.validate(sql, company_schema)


@pytest.mark.parametrize("sql", ACCEPTED)
def test_ordinary_queries_are_accepted(validate, sql):
    result = validate(sql)

    assert result.issues == []
    assert result.is_valid
    # Checking the output again must change nothing.
    assert validate(result.safe_sql).safe_sql == result.safe_sql


@pytest.mark.parametrize(("sql", "code"), REJECTED)
def test_unsafe_or_unusable_sql_is_rejected(validate, sql, code):
    result = validate(sql)

    assert not result.is_valid
    assert result.safe_sql is None
    assert code in [issue.code for issue in result.issues]


@pytest.mark.parametrize("position", POSITIONS)
def test_positions_accept_harmless_values(validate, position):
    """Without this, the next test could pass because the template itself is rejected."""
    assert validate(POSITIONS[position].format(x="1")).issues == []


@pytest.mark.parametrize("position", POSITIONS)
@pytest.mark.parametrize("kind", FORBIDDEN_EXPRESSIONS)
def test_forbidden_items_are_found_in_every_position(validate, position, kind):
    sql = POSITIONS[position].format(x=FORBIDDEN_EXPRESSIONS[kind])

    assert not validate(sql).is_valid, sql


def test_all_problems_are_reported_together(validate):
    result = validate("SELECT pg_sleep(1), version(), '1'::xml FROM orders")

    assert [i.code for i in result.issues] == [
        "forbidden_function",
        "forbidden_function",
        "forbidden_type",
    ]


def test_missing_and_hidden_tables_look_the_same(validate):
    """Otherwise the messages could be used to find out which hidden tables exist."""
    hidden = validate("SELECT * FROM pg_shadow").issues[0].message
    missing = validate("SELECT * FROM no_such_table").issues[0].message

    assert hidden.replace("pg_shadow", "X") == missing.replace("no_such_table", "X")


def test_tables_are_qualified_and_comments_removed(validate):
    result = validate("SELECT status /* secret */ FROM ORDERS -- note")

    assert " ".join(result.safe_sql.split()) == "SELECT status FROM public.ORDERS LIMIT 500"
    assert result.tables == ["public.orders"]


def test_cte_that_hides_a_table_is_left_alone(validate):
    result = validate("WITH orders AS (SELECT 1 AS x) SELECT x FROM orders")

    assert result.is_valid
    assert result.tables == []
    assert "public.orders" not in result.safe_sql


@pytest.mark.parametrize(
    ("tail", "limit", "enforced"),
    [
        ("", 500, True),
        ("LIMIT 5", 5, False),
        ("LIMIT 499", 499, False),
        ("LIMIT 500", 500, True),
        ("FETCH FIRST 5 ROWS ONLY", 5, False),
        ("FETCH NEXT ROW ONLY", 1, False),
        ("FETCH FIRST 9999 ROWS ONLY", 500, True),
        ("LIMIT 501", 500, True),
        ("LIMIT ALL", 500, True),
        ("LIMIT NULL", 500, True),
        ("UNION ALL SELECT order_id FROM orders", 500, True),
        ("UNION ALL SELECT order_id FROM orders LIMIT 7", 7, False),
    ],
)
def test_row_limit(validate, tail, limit, enforced):
    result = validate(f"SELECT order_id FROM orders {tail}")

    assert (result.row_limit, result.row_limit_enforced) == (limit, enforced)
    assert result.safe_sql.rstrip().endswith(f"LIMIT {limit}")


def test_limit_inside_a_subquery_does_not_count(validate):
    result = validate("SELECT a.order_id FROM (SELECT order_id FROM orders LIMIT 5) a, orders b")

    assert result.row_limit == 500


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT " + "(" * 4000 + "1" + ")" * 4000,
        "SELECT 1 WHERE " + " AND ".join(["1=1"] * 1200),
        " UNION ALL ".join(["SELECT 1"] * 600),
        "SELECT " + "+".join(["1"] * 4900),
        # Each alias doubles the previous one.
        "SELECT 1 AS a0, " + ", ".join(f"a{i}+a{i} AS a{i + 1}" for i in range(18)),
        "SELECT '" + "x" * MAX_SQL_LENGTH + "'",
    ],
    ids=["parentheses", "conditions", "unions", "sums", "aliases", "length"],
)
def test_huge_queries_are_rejected_quickly(validate, sql):
    started = time.perf_counter()

    assert not validate(sql).is_valid
    assert time.perf_counter() - started < 3


@pytest.mark.integration
@pytest.mark.parametrize(
    "sql",
    [
        "SELECT state, SUM(total) FROM orders GROUP BY state",
        "SELECT id FROM orders WHERE state = 'open'::it_shop.order_state",
        "WITH o AS (SELECT customer_id FROM orders) SELECT email FROM customers JOIN o ON o.customer_id = id",
        "SELECT n, n % 3 AS r FROM generate_series(1, 20) AS n WHERE n::text LIKE '%1%' ORDER BY n DESC",
    ],
)
def test_accepted_sql_runs_in_postgresql(online_client, online_settings, sql):
    result = online_client.post("/api/query/validate", json={"sql": sql}).json()
    assert result["is_valid"], result["issues"]

    database = Database(online_settings)
    with database.connect() as connection:
        connection.exec_driver_sql(
            result["safe_sql"], execution_options={"no_parameters": True}
        ).fetchall()
    database.close()


@pytest.mark.integration
@pytest.mark.parametrize("table", ["api_keys", "it_shop.api_keys", "it_private.salaries"])
def test_hidden_tables_are_rejected(online_client, table):
    """The role cannot read api_keys. It can read salaries, but the app hides that schema."""
    result = online_client.post("/api/query/validate", json={"sql": f"SELECT id FROM {table}"})

    assert result.json()["issues"][0]["code"] == "unknown_table"
