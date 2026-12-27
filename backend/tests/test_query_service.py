"""Correcting wrong SQL a limited number of times, and running only what was checked."""

import pytest
from sqlalchemy.exc import DBAPIError

from app.errors import (
    DatabaseBusyError,
    LLMResponseError,
    NothingToRunError,
    QueryFailedError,
    QueryRejectedError,
    QueryTimeoutError,
)
from app.llm.provider import SqlDraft
from tests.conftest import FakeProvider

QUESTION = "What does each product cost?"
GOOD = "SELECT price FROM products"
WRONG = "SELECT cost FROM products"
ALSO_WRONG = "SELECT product_cost FROM products"


def test_correct_sql_is_not_sent_back(make_service):
    provider = FakeProvider(GOOD)

    answer = make_service(provider).answer(QUESTION)

    assert answer.validation.is_valid
    assert answer.failed_attempts == []
    assert len(provider.prompts) == 1


def test_wrong_sql_is_corrected(make_service, history):
    provider = FakeProvider(WRONG, GOOD)

    answer = make_service(provider).answer(QUESTION)

    assert answer.validation.is_valid
    assert answer.sql == GOOD
    assert [attempt.sql for attempt in answer.failed_attempts] == [WRONG]
    assert "cost" in answer.failed_attempts[0].problems[0]
    assert answer.explanation
    # The costs of both calls count.
    assert (answer.input_tokens, answer.output_tokens) == (200, 40)
    assert history.get(answer.history_id).generated_sql == GOOD


def test_correction_prompt_has_the_attempts_and_the_same_question(make_service):
    provider = FakeProvider(WRONG, ALSO_WRONG, GOOD)

    make_service(provider).answer(QUESTION)

    first, second, third = [prompt.user for prompt in provider.prompts]
    assert "<failed_attempts>" not in first
    assert second.startswith(first)
    assert WRONG in second and ALSO_WRONG not in second
    assert WRONG in third and ALSO_WRONG in third


@pytest.mark.parametrize("limit", [0, 1, 2, 3])
def test_corrections_are_limited(make_service, history, limit):
    provider = FakeProvider(*[f"SELECT wrong_{n} FROM products" for n in range(10)])

    answer = make_service(provider, max_corrections=limit).answer(QUESTION)

    assert len(provider.prompts) == limit + 1
    assert not answer.validation.is_valid
    assert len(answer.failed_attempts) == limit
    entry = history.get(answer.history_id)
    assert (entry.status, entry.error_code) == ("rejected", "unknown_column")


def test_repeated_answer_stops_the_loop(make_service):
    provider = FakeProvider(WRONG)

    answer = make_service(provider, max_corrections=3).answer(QUESTION)

    assert len(provider.prompts) == 2
    assert answer.sql == WRONG
    assert not answer.validation.is_valid


@pytest.mark.parametrize(
    "sql", ["DROP TABLE products", "SELECT 1; SELECT 2", "SELECT price FROM products FOR UPDATE"]
)
def test_unsafe_sql_gets_no_second_chance(make_service, sql):
    provider = FakeProvider(sql, GOOD)

    answer = make_service(provider).answer(QUESTION)

    assert len(provider.prompts) == 1
    assert not answer.validation.is_valid


def test_corrected_sql_is_checked_like_any_other(make_service):
    answer = make_service(FakeProvider(WRONG, "DELETE FROM products")).answer(QUESTION)

    assert not answer.validation.is_valid
    assert answer.validation.safe_sql is None


def test_llm_failure_during_correction_keeps_the_first_answer(make_service):
    answer = make_service(FakeProvider(WRONG, LLMResponseError())).answer(QUESTION)

    assert answer.sql == WRONG
    assert not answer.validation.is_valid


def test_correction_can_end_in_a_question(make_service, history):
    draft = SqlDraft(outcome="clarification", sql=None, message="Cost to you or to customers?")

    answer = make_service(FakeProvider(WRONG, draft)).answer(QUESTION)

    assert (answer.outcome, answer.validation, answer.explanation) == ("clarification", None, [])
    assert history.get(answer.history_id).status == "unanswered"


def test_mistakes_that_only_postgresql_finds_are_corrected(make_service, fake_executor):
    fake_executor.plan_error = QueryFailedError("operator does not exist: text > integer.")
    provider = FakeProvider(GOOD, "SELECT product_name FROM products")

    answer = make_service(provider, max_corrections=1).answer(QUESTION)

    assert "operator does not exist" in provider.prompts[1].user
    assert answer.validation.issues[0].code == "rejected_by_database"
    assert answer.validation.safe_sql is None


@pytest.mark.parametrize(
    "error", [DatabaseBusyError(), QueryTimeoutError(), DBAPIError("x", None, Exception("x"))]
)
def test_answer_survives_when_postgresql_cannot_check_it(make_service, fake_executor, error):
    fake_executor.plan_error = error
    provider = FakeProvider(GOOD)

    answer = make_service(provider).answer(QUESTION)

    assert answer.validation.is_valid
    assert len(provider.prompts) == 1


def test_execution_never_changes_or_corrects_sql(make_service, fake_executor, history):
    provider = FakeProvider(GOOD)

    with pytest.raises(QueryRejectedError):
        make_service(provider).execute(WRONG)

    assert provider.prompts == []
    assert fake_executor.ran == []
    (entry,) = history.list(limit=10).entries
    assert (entry.status, entry.submitted_sql) == ("rejected", WRONG)


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (QueryTimeoutError(), "query_timeout"),
        (DBAPIError("x", None, Exception("secret detail")), "database_error"),
    ],
)
def test_failed_runs_are_saved(make_service, fake_executor, history, error, code):
    fake_executor.run_error = error

    with pytest.raises(type(error)):
        make_service(FakeProvider()).execute(GOOD)

    (entry,) = history.list(limit=10).entries
    assert (entry.status, entry.error_code) == ("failed", code)
    assert "secret" not in entry.model_dump_json()


def test_saved_sql_is_validated_again(make_service, fake_executor, history):
    """Stored SQL could have been changed, or the rules or tables may have."""
    history_id = history.add_question(QUESTION, "DROP TABLE products", "not_run")

    with pytest.raises(QueryRejectedError):
        make_service(FakeProvider()).run_again(history_id)

    assert fake_executor.ran == []


def test_running_again_uses_the_edited_sql(make_service, fake_executor, history):
    service = make_service(FakeProvider(GOOD))
    asked = service.answer(QUESTION)
    service.execute("SELECT price FROM products LIMIT 7", asked.history_id)

    service.run_again(asked.history_id)

    assert [sql.split()[-1] for sql in fake_executor.ran] == ["7", "7"]


def test_question_without_sql_cannot_be_run(make_service, history):
    history_id = history.add_question("How are we doing?", None, "unanswered")

    with pytest.raises(NothingToRunError):
        make_service(FakeProvider()).run_again(history_id)
