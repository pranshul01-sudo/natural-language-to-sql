"""The path from question to draft, with a fake LLM."""

import pytest
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql

from app.llm.mock_provider import MockProvider
from app.llm.prompt_builder import build_prompt
from app.llm.provider import SqlDraft
from app.llm.sql_generator import SqlGenerator
from tests.conftest import FakeProvider


def generator(schema, provider, max_tables=10) -> SqlGenerator:
    return SqlGenerator(lambda: schema, provider, max_tables)


def test_sql_result_includes_context_and_timings(company_schema, fake_provider):
    result = generator(company_schema, fake_provider).generate("How many products are there?")

    assert result.outcome == "sql"
    assert result.sql == "SELECT 1"
    assert [(t.name, t.reason) for t in result.tables] == [("products", "matched")]
    assert (result.provider, result.model) == ("fake", "fake-1")
    assert (result.input_tokens, result.output_tokens) == (100, 20)
    assert result.retrieval_ms >= 0
    assert result.llm_ms >= 0


def test_llm_sees_only_the_selected_tables(company_schema, fake_provider):
    generator(company_schema, fake_provider).generate("How many products are there?")

    (prompt,) = fake_provider.prompts
    assert "TABLE public.products" in prompt.user
    assert "employees" not in prompt.user
    assert "salary" not in prompt.user


def test_clarification_is_passed_on(company_schema):
    draft = SqlDraft(outcome="clarification", sql=None, message="Best by revenue or by count?")

    result = generator(company_schema, FakeProvider(draft)).generate("Best products?")

    assert result.outcome == "clarification"
    assert result.sql is None
    assert result.message == "Best by revenue or by count?"


def test_no_match_in_a_large_schema_asks_without_calling_the_llm(company_schema, fake_provider):
    result = generator(company_schema, fake_provider, max_tables=3).generate("How are we doing?")

    assert result.outcome == "clarification"
    assert "categories" in result.message
    assert fake_provider.prompts == []
    assert result.llm_ms is None


def test_empty_database_is_explained(company_schema, fake_provider):
    empty = company_schema.model_copy(update={"tables": []})

    result = generator(empty, fake_provider).generate("Show all customers")

    assert result.outcome == "clarification"
    assert "no tables" in result.message
    assert fake_provider.prompts == []


@pytest.mark.parametrize(
    "fields",
    [
        {"outcome": "sql", "sql": None, "message": None},
        {"outcome": "sql", "sql": "   ", "message": "Here you go"},
        {"outcome": "clarification", "sql": None, "message": " "},
        {"outcome": "unsupported", "sql": "SELECT 1", "message": None},
        {"outcome": "something else", "sql": "SELECT 1", "message": None},
    ],
)
def test_incomplete_drafts_are_rejected(fields):
    with pytest.raises(ValidationError):
        SqlDraft(**fields)


def test_sql_is_dropped_when_the_outcome_is_not_sql():
    draft = SqlDraft(outcome="unsupported", sql="DROP TABLE orders", message="Read-only")

    assert draft.sql is None


def test_mock_provider_previews_the_best_table_and_says_so(company_schema):
    tables = [t for t in company_schema.tables if t.name == "products"]

    draft = MockProvider().generate_sql(build_prompt("Products?", tables)).draft

    assert draft.sql == (
        "SELECT product_id, product_name, category_id, price, stock_quantity\n"
        "FROM public.products\nLIMIT 10;"
    )
    assert "does not answer" in draft.message


def test_mock_provider_quotes_unusual_names(company_schema):
    products = next(t for t in company_schema.tables if t.name == "products")
    odd = products.model_copy(update={"name": 'Odd "Name"'})

    sql = MockProvider().generate_sql(build_prompt("?", [odd])).draft.sql

    assert postgresql.dialect().identifier_preparer.quote('Odd "Name"') == '"Odd ""Name"""'
    assert 'FROM public."Odd ""Name"""' in sql
