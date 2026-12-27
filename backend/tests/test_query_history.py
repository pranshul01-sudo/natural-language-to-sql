"""The history: what is saved, what is never overwritten, and what happens in an outage."""

import logging
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError

from app.errors import HistoryNotFoundError, HistoryUnavailableError
from app.repositories.query_history import (
    HistoryEntry,
    QueryHistory,
    RunOutcome,
    create_history_engine,
)
from tests.conftest import IntegrationSettings

SUCCESS = RunOutcome(submitted_sql="SELECT 2", status="succeeded", execution_ms=3.5, row_count=4)
FAILURE = RunOutcome(submitted_sql="SELECT 3", status="failed", error_code="query_timeout")


def test_first_run_completes_the_question(history):
    question_id = history.add_question("How many?", "SELECT 1", "not_run")

    assert history.add_run(question_id, SUCCESS) == question_id

    entry = history.get(question_id)
    assert (entry.question, entry.generated_sql) == ("How many?", "SELECT 1")
    # Both are kept, so it stays visible that the user edited the SQL.
    assert entry.submitted_sql == "SELECT 2"
    assert (entry.status, entry.execution_ms, entry.row_count) == ("succeeded", 3.5, 4)


def test_later_runs_do_not_overwrite_earlier_ones(history):
    question_id = history.add_question("How many?", "SELECT 1", "not_run")
    history.add_run(question_id, SUCCESS)

    second_id = history.add_run(question_id, FAILURE)

    assert second_id != question_id
    assert history.get(question_id).status == "succeeded"
    second = history.get(second_id)
    assert (second.question, second.generated_sql) == ("How many?", "SELECT 1")
    assert (second.status, second.error_code) == ("failed", "query_timeout")
    assert (second.execution_ms, second.row_count) == (None, None)


@pytest.mark.parametrize("history_id", [None, 999])
def test_sql_without_a_question_is_saved(history, history_id):
    entry = history.get(history.add_run(history_id, SUCCESS))

    assert (entry.question, entry.generated_sql, entry.submitted_sql) == (None, None, "SELECT 2")


def test_paging_is_newest_first_and_stable(history):
    ids = [history.add_question(f"Question {n}", None, "unanswered") for n in range(5)]

    first = history.list(limit=2)
    history.add_question("Asked while someone is paging", None, "unanswered")
    second = history.list(limit=2, before_id=first.next_before_id)
    last = history.list(limit=2, before_id=second.next_before_id)

    seen = [entry.id for page in (first, second, last) for entry in page.entries]
    assert seen == ids[::-1]
    assert last.next_before_id is None


def test_exact_page_has_no_next_page(history):
    history.add_question("Only one", None, "unanswered")

    assert history.list(limit=1).next_before_id is None


def test_empty_history(history):
    assert history.list(limit=10).entries == []
    with pytest.raises(HistoryNotFoundError):
        history.get(1)


def test_result_rows_have_nowhere_to_be_stored():
    assert set(HistoryEntry.model_fields) == {
        "id", "question", "generated_sql", "submitted_sql", "status", "error_code",
        "execution_ms", "row_count", "created_at",
    }  # fmt: skip


def test_outage_does_not_break_saving_and_leaks_nothing(offline_settings, caplog):
    store = QueryHistory(create_history_engine(offline_settings))

    with caplog.at_level(logging.DEBUG):
        assert store.add_question("Is Asha Rao a customer?", "SELECT 1", "not_run") is None
        with pytest.raises(HistoryUnavailableError):
            store.list(limit=1)

    assert "Query history was not saved: OperationalError" in caplog.text
    assert "Asha" not in caplog.text
    assert "hunter3" not in caplog.text


@pytest.mark.integration
def test_simultaneous_runs_are_all_kept(online_settings, test_owner_engine):
    """Several workers start at once, create the table together and run one question."""
    with test_owner_engine.begin() as connection:
        connection.execute(text("DROP TABLE IF EXISTS query_history"))
    stores = [QueryHistory(create_history_engine(online_settings)) for _ in range(4)]
    with ThreadPoolExecutor(8) as threads:
        asked = list(
            threads.map(lambda s: s.add_question("Race?", "SELECT 1", "not_run"), stores)
        )
        saved = list(threads.map(lambda n: stores[n % 4].add_run(asked[0], SUCCESS), range(8)))

    assert None not in asked + saved
    assert len(set(saved)) == 8
    assert saved.count(asked[0]) == 1
    assert stores[0].get(asked[0]).created_at.utcoffset().total_seconds() == 0
    for store in stores:
        store.close()


@pytest.mark.integration
def test_role_that_runs_generated_sql_cannot_open_the_history():
    """Only tries to connect to the real history database. Nothing is read or changed."""
    env = IntegrationSettings()
    url = create_engine("postgresql+psycopg://").url.set(
        username="nl2sql_reader",
        password=env.target_db_password.get_secret_value(),
        host=env.target_db_host,
        port=env.target_db_port,
        database="nl2sql_app",
    )
    engine = create_engine(url, connect_args={"connect_timeout": 5})

    with pytest.raises(OperationalError, match="permission denied for database"):
        engine.connect()
