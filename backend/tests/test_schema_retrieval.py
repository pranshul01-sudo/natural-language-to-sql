"""Which tables are chosen for a question. Uses the saved sample schema, not a database."""

import pytest

from app.database.models import ColumnInfo, DatabaseSchema, ForeignKeyInfo, TableInfo
from app.services.schema_retrieval import select_tables
from app.services.vocabulary import words
from tests.retrieval_cases import HELD_OUT, SPEC, TUNING

# Real gaps, kept visible. strict=True makes the test fail if one starts working, so this
# list cannot go stale.
KNOWN_MISSES = {
    # "sales" is read as orders. Measuring them in money also needs order_items.
    "What was our best month for sales?",
}

CASES = [
    pytest.param(
        question,
        set(needed.split()),
        marks=[pytest.mark.xfail(strict=True)] if question in KNOWN_MISSES else [],
    )
    for question, needed in (SPEC | TUNING | HELD_OUT).items()
]


def names(selected) -> list[str]:
    return [item.table.name for item in selected]


@pytest.mark.parametrize(("question", "needed"), CASES)
def test_needed_tables_are_selected(company_schema, question, needed):
    assert needed <= set(names(select_tables(company_schema, question, max_tables=10)))


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("Find all products whose price is greater than 500.", ["products"]),
        ("Show the highest-paid employees in each department.", ["employees", "departments"]),
        ("Find customers who have never placed an order.", ["orders", "customers"]),
    ],
)
def test_unrelated_tables_are_left_out(company_schema, question, expected):
    assert sorted(names(select_tables(company_schema, question, 10))) == sorted(expected)


def reasons(schema, question) -> dict[str, str]:
    return {item.table.name: item.reason for item in select_tables(schema, question, 10)}


def test_join_path_is_filled_in(company_schema):
    # customers and products are linked only through orders and order_items.
    chosen = reasons(company_schema, "customers and products")

    assert chosen == {
        "customers": "matched",
        "products": "matched",
        "orders": "join path",
        "order_items": "join path",
    }


def test_time_questions_get_a_table_with_dates(company_schema):
    assert reasons(company_schema, "Total revenue each month")["orders"] == "date column"
    assert "orders" not in reasons(company_schema, "Price of products")


def test_unclear_words_add_linked_tables(company_schema):
    assert reasons(company_schema, "Who runs each department?") == {
        "departments": "matched",
        "employees": "linked, unclear word",
    }


def test_unclear_words_look_through_a_junction_table(company_schema):
    # "laptop" is stored in products, which order_items links to orders.
    chosen = reasons(company_schema, "Which customers bought a laptop?")

    assert chosen["order_items"] == chosen["products"] == "linked, unclear word"
    # Tables behind an ordinary table are not added.
    assert "categories" not in chosen and "departments" not in chosen


def test_only_a_key_made_of_references_makes_a_junction_table(company_schema):
    schema = company_schema.model_copy(deep=True)
    next(table for table in schema.tables if table.name == "order_items").primary_key = []

    assert "products" not in reasons(schema, "Which customers bought a laptop?")


def test_no_match_sends_a_small_schema_but_not_a_large_one(company_schema):
    assert len(select_tables(company_schema, "How are we doing?", max_tables=7)) == 7
    assert select_tables(company_schema, "How are we doing?", max_tables=6) == []


def test_result_is_repeatable(company_schema):
    question = "Revenue per customer and category for each sales rep"
    first = names(select_tables(company_schema, question, 10))

    assert all(names(select_tables(company_schema, question, 10)) == first for _ in range(5))


def test_works_with_an_unrelated_schema():
    """Guards against rules that only fit the sample database."""

    def make(name, columns, foreign_keys=()):
        return TableInfo(
            schema_name="clinic",
            name=name,
            columns=[
                ColumnInfo(name=c, data_type=t, nullable=False, is_primary_key=c == "id")
                for c, t in columns.items()
            ],
            primary_key=["id"],
            foreign_keys=[
                ForeignKeyInfo(
                    columns=[column],
                    referred_schema="clinic",
                    referred_table=table,
                    referred_columns=["id"],
                )
                for column, table in foreign_keys
            ],
            unique_constraints=[],
        )

    schema = DatabaseSchema(
        database="clinic",
        inspected_at="2026-01-01T00:00:00Z",
        inspection_ms=0,
        tables=[
            make("Patients", {"id": "INTEGER", "fullName": "TEXT", "bloodType": "TEXT"}),
            make("Doctors", {"id": "INTEGER", "speciality": "TEXT"}),
            make(
                "Appointments",
                {"id": "INTEGER", "patientId": "INTEGER", "doctorId": "INTEGER", "startsAt": "TIMESTAMP"},
                [("patientId", "Patients"), ("doctorId", "Doctors")],
            ),
            make("Suppliers", {"id": "INTEGER", "phone": "TEXT"}),
        ],
    )

    assert names(select_tables(schema, "Count patients by blood type", 10)) == ["Patients"]
    assert set(names(select_tables(schema, "Which doctors saw patients last week?", 10))) == {
        "Doctors",
        "Patients",
        "Appointments",
    }


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("OrderItems", ["order", "item"]),
        ("order_items", ["order", "item"]),
        ("Categories, boxes & addresses!", ["category", "box", "address"]),
        ("ग्राहक", ["ग्राहक"]),
    ],
)
def test_words_are_split_and_made_singular(text, expected):
    assert words(text) == expected
