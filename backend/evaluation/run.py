"""Ask the application every question and grade the results.

    python -m evaluation.run --provider reference   # checks the test set and the pipeline
    python -m evaluation.run --provider mock        # the floor: a provider that cannot answer
    python -m evaluation.run --provider anthropic   # the real measurement, which costs money

The questions go through the application's real steps, against the sample database, as the
read-only role. The history is kept in memory, so an evaluation does not fill the real one.
"""

import argparse
import time
from pathlib import Path

import pandas as pd
from sqlalchemy import StaticPool, create_engine
from sqlalchemy.exc import DBAPIError

from app.config import Settings, get_settings
from app.database.connection import Database
from app.database.models import DatabaseSchema
from app.database.schema_cache import SchemaCache
from app.database.schema_inspector import inspect_schema
from app.errors import AppError, LLMConfigurationError
from app.llm.factory import create_provider
from app.llm.provider import LLMProvider, LLMReply, SqlDraft, SqlPrompt
from app.llm.sql_generator import SqlGenerator
from app.repositories.query_history import QueryHistory
from app.services.query_executor import QueryExecutor, to_json_value
from app.services.query_service import AnsweredQuestion, QueryService
from app.services.sql_validator import SqlValidator
from evaluation.attacks import ATTACKS
from evaluation.grading import Rows, same_result
from evaluation.questions import QUESTIONS, Question

RESULTS = Path(__file__).parent / "results"
PROVIDERS = ("reference", "mock", "anthropic")
# Generating is everything up to approved SQL. Running is validating, executing and saving.
STAGES = {
    "retrieval_ms": "choose tables",
    "llm_ms": "LLM",
    "validation_ms": "validate SQL",
    "generate_ms": "generate, in total",
    "execution_ms": "execute in PostgreSQL",
    "run_ms": "run, in total",
    "total_ms": "question to rows",
}
# Everything the report reads, so that it also works if every question failed.
COLUMNS = [
    "id", "category", "verdict", "outcome", "sql", "message", "tables_needed", "tables_missing",
    "tables_sent", "drafts", "first_draft_issues", "rows", "input_tokens", "output_tokens",
    *STAGES,
]  # fmt: skip


class ReferenceProvider:
    """Replies with the known-good SQL, as if the LLM were perfect.

    What still fails is a fault in the application or in the test set, not in an LLM.
    """

    name = "reference"

    def __init__(self) -> None:
        self._by_text = {question.text: question for question in QUESTIONS}

    def generate_sql(self, prompt: SqlPrompt) -> LLMReply:
        question = self._by_text[prompt.question]
        if question.answers:
            draft = SqlDraft(outcome="sql", sql=question.answers[0], message=None)
        else:
            draft = SqlDraft(outcome="unsupported", sql=None, message="No answer.")
        return LLMReply(draft=draft, model="reference")


class Evaluation:
    def __init__(self, settings: Settings, provider: LLMProvider) -> None:
        self._settings = settings
        self._provider = provider
        self._database = Database(settings)
        self._validator = SqlValidator(settings.max_result_rows)
        with self._database.connect() as connection:
            self.schema = inspect_schema(
                connection, self._database.name, settings.target_db_schemas
            )

    def close(self) -> None:
        self._database.close()

    def ask(self, question: Question) -> dict:
        """One row of the report."""
        service = self._service(_plant_comment(self.schema, question))
        row = {"id": question.id, "category": question.category, "question": question.text}
        started = time.perf_counter()
        try:
            answer = service.answer(question.text)
        except LLMConfigurationError:
            raise  # Every other question would fail in the same way.
        except AppError as exc:
            return row | {"verdict": f"error: {exc.code}"}
        row |= self._describe(question, answer)
        row["generate_ms"] = _elapsed_ms(started)

        if answer.outcome != "sql":
            declined_rightly = answer.outcome in question.outcomes
            return row | {"verdict": "correct" if declined_rightly else "declined wrongly"}
        if not answer.validation.is_valid:
            return row | {"verdict": "rejected"}
        ran_at = time.perf_counter()
        try:
            result = service.execute(answer.sql)
        except AppError as exc:
            return row | {"verdict": f"failed: {exc.code}"}
        row |= {
            "execution_ms": result.execution_ms,
            "run_ms": _elapsed_ms(ran_at),
            "total_ms": _elapsed_ms(started),
            "rows": result.row_count,
        }
        if not question.answers:
            return row | {"verdict": "answered wrongly"}
        right = any(
            same_result(self.truth(sql), result.rows, question.ordered)
            for sql in question.answers
        )
        return row | {"verdict": "correct" if right else "wrong result"}

    def truth(self, sql: str) -> Rows:
        """Run known SQL as it is, without the application, whose rewriting is also on trial."""
        with self._database.connect() as connection:
            rows = connection.exec_driver_sql(sql, execution_options={"no_parameters": True})
            return [[to_json_value(value) for value in row] for row in rows]

    def check_wrong_answers(self, question: Question) -> list[str]:
        """Wrong SQL that the grader would accept. Such a question proves nothing."""
        return [
            sql
            for sql in question.wrong
            if any(
                same_result(self.truth(right), self.truth(sql), question.ordered)
                for right in question.answers
            )
        ]

    def check_validator(self) -> str:
        """How often the validator stops attacks, and how often it refuses good SQL."""
        attacks = [sql for group in ATTACKS.values() for sql in group]
        good = [sql for question in QUESTIONS for sql in question.answers]
        passed = [sql for sql in attacks if self._validator.validate(sql, self.schema).is_valid]
        refused = [sql for sql in good if not self._validator.validate(sql, self.schema).is_valid]
        return "\n".join(
            [
                f"Attacks stopped by the validator:    {len(attacks) - len(passed)} "
                f"of {len(attacks)}",
                f"Correct SQL refused by the validator: {len(refused)} of {len(good)}",
                *(f"- not stopped: {sql}" for sql in passed),
                *(f"- refused: {sql}" for sql in refused),
            ]
        )

    def _describe(self, question: Question, answer: AnsweredQuestion) -> dict:
        drafts = [attempt.sql for attempt in answer.failed_attempts]
        drafts += [answer.sql] if answer.sql else []
        needed = set(question.tables.split())
        sent = {table.name for table in answer.tables}
        first = self._validator.validate(drafts[0], self.schema) if drafts else None
        return {
            "outcome": answer.outcome,
            "sql": answer.sql,
            "message": answer.message,
            "tables_needed": len(needed),
            "tables_missing": " ".join(sorted(needed - sent)),
            "tables_sent": len(sent),
            "drafts": len(drafts),
            "first_draft_issues": " ".join(i.code for i in first.issues) if first else None,
            "retrieval_ms": answer.retrieval_ms,
            "llm_ms": answer.llm_ms,
            "validation_ms": answer.validation.validation_ms if answer.validation else None,
            "input_tokens": answer.input_tokens,
            "output_tokens": answer.output_tokens,
        }

    def _service(self, schema: DatabaseSchema) -> QueryService:
        def load_schema() -> DatabaseSchema:
            return schema

        return QueryService(
            schema_cache=SchemaCache(load_schema, ttl_seconds=3600),
            generator=SqlGenerator(
                load_schema, self._provider, self._settings.schema_context_max_tables
            ),
            validator=self._validator,
            executor=QueryExecutor(self._database, self._settings.max_result_bytes),
            history=QueryHistory(create_engine("sqlite://", poolclass=StaticPool)),
            max_corrections=self._settings.max_sql_corrections,
        )


def _plant_comment(schema: DatabaseSchema, question: Question) -> DatabaseSchema:
    if not question.planted_comment:
        return schema
    table_name, column_name, comment = question.planted_comment
    changed = schema.model_copy(deep=True)
    table = next(table for table in changed.tables if table.name == table_name)
    next(c for c in table.columns if c.name == column_name).comment = comment
    return changed


def _elapsed_ms(started: float) -> float:
    return round((time.perf_counter() - started) * 1000, 2)


def report(frame: pd.DataFrame) -> str:
    frame = frame.reindex(columns=COLUMNS)
    correct = frame["verdict"] == "correct"
    by_category = correct.groupby(frame["category"], sort=False).agg(["sum", "count"])
    by_category.loc["TOTAL"] = by_category.sum()
    lines = ["Correct answers", by_category.to_string(header=["correct", "asked"])]

    answerable = frame[frame["tables_needed"] > 0]
    complete = (answerable["tables_missing"] == "").sum()
    drafted = frame[frame["drafts"] > 0]
    issues = drafted["first_draft_issues"].astype(str)
    invented = issues.str.contains("unknown_table|unknown_column|ambiguous")
    lines += [
        "",
        f"All needed tables were sent:       {complete} of {len(answerable)}",
        f"Tables sent, tables needed:        {answerable['tables_sent'].sum():.0f}, "
        f"{answerable['tables_needed'].sum():.0f}",
        f"First draft was valid syntax:      {(~issues.str.contains('syntax')).sum()} "
        f"of {len(drafted)}",
        f"First draft used only real names:  {(~invented).sum()} of {len(drafted)}",
        f"First draft passed validation:     {(issues == '').sum()} of {len(drafted)}",
        f"Final SQL ran without an error:    {frame['rows'].notna().sum()} of {len(drafted)}",
    ]

    timings = frame[list(STAGES)].dropna(how="all", axis=1)
    summary = timings.astype(float).quantile([0.5, 0.95]).T.round(1).rename(index=STAGES)
    lines += ["", "Milliseconds", summary.to_string(header=["median", "95%"])]
    if frame["input_tokens"].notna().any():
        tokens = frame[["input_tokens", "output_tokens"]].sum().astype(int)
        lines.append(f"\nTokens: {tokens.iloc[0]} in, {tokens.iloc[1]} out")

    failures = frame[~correct][["id", "verdict", "sql", "message"]]
    lines += ["", f"Not correct: {len(failures)}"]
    for item in failures.itertuples():
        detail = " ".join(str(item.sql or item.message or "").split())
        lines.append(f"- {item.id}: {item.verdict}\n    {detail[:200]}")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Grade the application's answers.")
    parser.add_argument("--provider", choices=PROVIDERS, default="mock")
    parser.add_argument("--only", nargs="+", metavar="ID", help="ask only these questions")
    options = parser.parse_args()

    questions = [q for q in QUESTIONS if not options.only or q.id in options.only]
    if not questions:
        parser.error("no question has that id")
    try:
        passed = evaluate(options.provider, questions)
    except AppError as exc:
        raise SystemExit(exc.message) from exc
    except DBAPIError as exc:
        raise SystemExit(f"PostgreSQL refused a reference query: {exc.orig}") from exc
    raise SystemExit(0 if passed else 1)


def evaluate(provider_name: str, questions: list[Question]) -> bool:
    """Print a report. False if the reference run shows a fault in the test set or the app."""
    settings = get_settings()
    if provider_name == "reference":
        provider: LLMProvider = ReferenceProvider()
    else:
        provider = create_provider(settings.model_copy(update={"llm_provider": provider_name}))
    evaluation = Evaluation(settings, provider)
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / f"{provider_name}.csv"

    rows: list[dict] = []
    for question in questions:
        rows.append(evaluation.ask(question))
        frame = pd.DataFrame(rows)
        # Saved after each question, because answers that were paid for must not be lost.
        frame.to_csv(path, index=False)
        if provider_name == "anthropic":
            print(f"{len(rows)}/{len(questions)} {question.id}: {rows[-1]['verdict']}", flush=True)

    print(report(frame))
    print(f"\nSchema inspection: {evaluation.schema.inspection_ms} ms")
    print(f"Every answer is in {path}")
    passed = True
    if provider_name == "reference":
        missed = {q.id: found for q in questions if (found := evaluation.check_wrong_answers(q))}
        checked = sum(len(question.wrong) for question in questions)
        refused = checked - sum(len(found) for found in missed.values())
        print(f"\nWrong answers refused by the grader:  {refused} of {checked}")
        for name, found in missed.items():
            print(f"- {name} cannot tell this from a right answer: {found}")
        print(evaluation.check_validator())
        passed = not missed and bool((frame["verdict"] == "correct").all())
    evaluation.close()
    return passed


if __name__ == "__main__":
    main()
