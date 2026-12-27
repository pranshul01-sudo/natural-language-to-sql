"""Schema inspection against a real PostgreSQL server."""

import pytest

from app.database.connection import Database
from app.database.schema_inspector import inspect_schema

pytestmark = pytest.mark.integration


@pytest.fixture
def inspect_as_reader(online_settings):
    database = Database(online_settings)

    def run(schemas):
        with database.connect() as connection:
            return inspect_schema(connection, database.name, schemas)

    yield run
    database.close()


@pytest.fixture
def tables(inspect_as_reader):
    return {table.name: table for table in inspect_as_reader(["it_shop"]).tables}


def test_columns_types_and_nullability(tables):
    columns = [(c.name, c.data_type, c.nullable) for c in tables["customers"].columns]

    assert columns == [
        ("id", "INTEGER", False),
        ("email", "VARCHAR(255)", False),
        ("nickname", "TEXT", True),
    ]


def test_enum_values_and_comments(tables):
    columns = {c.name: c for c in tables["orders"].columns}

    assert columns["state"].data_type == "it_shop.order_state"
    assert columns["state"].enum_values == ["open", "closed"]
    assert columns["total"].data_type == "NUMERIC(10, 2)"
    assert columns["total"].comment == "Total in USD"
    assert columns["total"].enum_values is None


def test_primary_keys_and_unique_constraints(tables):
    assert tables["customers"].primary_key == ["id"]
    assert tables["customers"].unique_constraints == [["email"]]
    assert tables["order_lines"].primary_key == ["order_id", "line_number"]
    assert [c.is_primary_key for c in tables["customers"].columns] == [True, False, False]


def test_relationships_include_composite_keys(inspect_as_reader):
    assert inspect_as_reader(["it_shop"]).relationships == [
        "it_shop.order_lines.order_id -> it_shop.orders.id",
        "it_shop.orders.customer_id -> it_shop.customers.id",
        "it_shop.shipments.(order_id, line_number) -> it_shop.order_lines.(order_id, line_number)",
    ]


def test_tables_without_select_permission_are_hidden(inspect_as_reader):
    schema = inspect_as_reader(["it_shop"])

    # Covers the table itself and the foreign key that points at it.
    assert "api_keys" not in [table.name for table in schema.tables]
    assert "api_keys" not in " ".join(schema.relationships)


def test_only_configured_schemas_are_inspected(inspect_as_reader):
    assert "salaries" not in inspect_as_reader(["it_shop"]).model_dump_json()
    assert [t.name for t in inspect_as_reader(["it_private"]).tables] == ["salaries"]


def test_unknown_schema_has_no_tables(inspect_as_reader):
    assert inspect_as_reader(["does_not_exist"]).tables == []
