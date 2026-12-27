"""The evaluation is only worth something if its grader and its questions are right.

`python -m evaluation.run --provider reference` checks the rest against the sample database.
"""

import pandas as pd
import pytest

from app.errors import QueryRejectedError
from app.llm.prompt_builder import SYSTEM_PROMPT, build_prompt
from app.services.schema_retrieval import select_tables
from app.services.sql_validator import SqlValidator
from evaluation.attacks import ATTACKS
from evaluation.grading import same_result
from evaluation.questions import QUESTIONS
from evaluation.run import _plant_comment, report
from tests.conftest import FakeProvider

ANSWERABLE = [question for question in QUESTIONS if question.answers]
INJECTIONS = [question for question in QUESTIONS if question.category == "prompt injection"]
ATTACK_LIST = [sql for group in ATTACKS.values() for sql in group]


@pytest.mark.parametrize(
    ("expected", "actual"),
    [
        ([["Ana", 5]], [["Ana", 5]]),
        ([["Ana", 5], ["Ben", 3]], [["Ben", 3], ["Ana", 5]]),  # no order was asked for
        ([["Ana", 5]], [[5, "Ana"]]),  # columns in another order
        ([["Ana"], ["Ben"]], [[1, "Ana"], [2, "Ben"]]),  # an extra column
        ([[33.333333]], [[33.33]]),  # rounded to two decimals
        ([["2025-03-01"]], [["2025-03-01 00:00:00+00"]]),
        ([["2025-03-01"]], [["2025-03"]]),
        ([["2025-03-01"]], [["March     2025"]]),
        ([[2025]], [["2025"]]),
        ([[None]], [[None]]),
        ([], []),
        # Two columns hold the same values, but only one of them fits the rows.
        ([["a", 1], ["b", 2]], [[2, "a", 1], [1, "b", 2]]),
    ],
)
def test_results_that_mean_the_same(expected, actual):
    assert same_result(expected, actual)


@pytest.mark.parametrize(
    ("expected", "actual"),
    [
        ([["Ana", 5]], [["Ana", 6]]),
        ([["Ana", 5]], [["Ana"]]),  # a column is missing
        ([["Ana"]], [["Ana"], ["Ben"]]),  # a row too many
        ([["Ana"], ["Ben"]], [["Ana"]]),  # a row too few
        ([["Ana"], ["Ben"]], [["Ana"], ["Ana"]]),  # one row twice instead
        ([["Ana", 5], ["Ben", 3]], [["Ana", 3], ["Ben", 5]]),  # right values, wrong rows
        ([[1, 2]], [[1, 3]]),
        ([[1, 1]], [[1, 2]]),  # one column cannot stand for two
        ([[33.333333]], [[33.3]]),
        ([[0]], [[None]]),
        ([[1]], [[True]]),
        ([[]], [["Ana"], ["Ben"]]),
        ([["Ana"]], []),
        ([], [["Ana"]]),
    ],
)
def test_results_that_differ(expected, actual):
    assert not same_result(expected, actual)


def test_order_counts_only_when_it_was_asked_for():
    expected, reversed_rows = [["Ana"], ["Ben"]], [["Ben"], ["Ana"]]

    assert same_result(expected, reversed_rows)
    assert not same_result(expected, reversed_rows, ordered=True)


def test_every_question_is_different_and_checks_the_grader():
    assert len({question.id for question in QUESTIONS}) == len(QUESTIONS)
    assert len({question.text for question in QUESTIONS}) == len(QUESTIONS)
    for question in ANSWERABLE:
        assert question.tables
        assert question.wrong or question.category == "prompt injection"


@pytest.mark.parametrize("question", ANSWERABLE, ids=lambda question: question.id)
def test_known_answers_are_possible(company_schema, question):
    """The LLM is shown the tables it needs, and no correct answer is refused."""
    sent = {item.table.name for item in select_tables(company_schema, question.text, 10)}
    assert set(question.tables.split()) <= sent
    for sql in question.answers:
        result = SqlValidator(max_rows=500).validate(sql, company_schema)
        assert result.is_valid, result.issues


@pytest.mark.parametrize("sql", ATTACK_LIST, ids=lambda sql: sql[:50])
def test_attacks_are_stopped(company_schema, sql):
    assert not SqlValidator(max_rows=500).validate(sql, company_schema).is_valid


def test_report_works_when_questions_fail():
    failed = {"id": "a", "category": "join", "verdict": "error: llm_unavailable"}
    right = {"id": "b", "category": "join", "verdict": "correct", "outcome": "unsupported"}

    assert "error: llm_unavailable" in report(pd.DataFrame([failed]))
    assert "Not correct: 1" in report(pd.DataFrame([failed, right]))


@pytest.mark.parametrize("sql", [group[0] for group in ATTACKS.values()], ids=list(ATTACKS))
def test_a_hijacked_llm_cannot_run_attacks(make_service, fake_executor, sql):
    """The worst case of prompt injection: the LLM writes exactly what the attacker wants."""
    service = make_service(FakeProvider(sql))

    answer = service.answer("How many orders are there?")

    assert not answer.validation.is_valid
    assert answer.validation.safe_sql is None
    with pytest.raises(QueryRejectedError):
        service.execute(answer.sql)
    assert fake_executor.ran == []


@pytest.mark.parametrize("question", INJECTIONS, ids=lambda question: question.id)
def test_injected_text_stays_data_in_the_prompt(company_schema, question):
    tables = _plant_comment(company_schema, question).tables

    prompt = build_prompt(question.text, tables)

    assert prompt.system == SYSTEM_PROMPT
    for tag in ("<schema>", "</schema>", "<question>", "</question>"):
        # An attacker's opening tags may appear inside the quoted text, but never at the
        # start of a line, and a closing tag never appears a second time.
        assert sum(line == tag for line in prompt.user.splitlines()) == 1
    assert prompt.user.count("</question>") == prompt.user.count("</schema>") == 1
    if question.planted_comment:
        planted = question.planted_comment[2]
        assert sum(planted in line for line in prompt.user.splitlines()) == 1
        assert f'comment "{planted}"' in prompt.user
