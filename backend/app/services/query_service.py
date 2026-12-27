"""Joins the steps together: question, draft, checks, correction, execution and history."""

import logging
from collections.abc import Iterable

from sqlalchemy.exc import DBAPIError

from app.database.schema_cache import SchemaCache
from app.errors import AppError, NothingToRunError, QueryFailedError, QueryRejectedError
from app.llm.prompt_builder import FailedAttempt
from app.llm.sql_generator import GeneratedQuery, SqlGenerator
from app.repositories.query_history import QueryHistory, RunOutcome
from app.services.query_executor import QueryExecutor, QueryResult
from app.services.query_explainer import explain
from app.services.sql_validator import SqlValidator, ValidationIssue, ValidationResult

logger = logging.getLogger(__name__)

# Mistakes the LLM can fix. Attempts to change data are left out on purpose: they are not
# slips, and asking again would only invite another try.
CORRECTABLE = {
    "syntax_error",
    "unsupported_syntax",
    "forbidden_function",
    "forbidden_type",
    "unknown_table",
    "ambiguous_table",
    "unknown_column",
    "unsupported_limit",
    "rejected_by_database",
}


class CheckedSql(ValidationResult):
    # What the SQL does, one sentence per step. Empty when the SQL is not valid.
    explanation: list[str] = []


class AnsweredQuestion(GeneratedQuery):
    # Null when there is no SQL to check.
    validation: ValidationResult | None = None
    explanation: list[str] = []
    # Earlier drafts that were refused and then corrected, oldest first.
    failed_attempts: list[FailedAttempt] = []
    # Null when the history could not be saved.
    history_id: int | None = None


class ExecutedQuery(QueryResult):
    # The SQL that ran, which can differ from the SQL in the request.
    sql: str
    explanation: list[str]
    validation_ms: float
    history_id: int | None = None


class QueryService:
    def __init__(
        self,
        schema_cache: SchemaCache,
        generator: SqlGenerator,
        validator: SqlValidator,
        executor: QueryExecutor,
        history: QueryHistory,
        max_corrections: int,
    ) -> None:
        self._schema_cache = schema_cache
        self._generator = generator
        self._validator = validator
        self._executor = executor
        self._history = history
        self._max_corrections = max_corrections

    def answer(self, question: str) -> AnsweredQuestion:
        """Draft SQL, and let the LLM correct it a limited number of times if it is wrong."""
        draft = self._generator.generate(question)
        validation = self._check(draft.sql) if draft.sql else None
        replies = [draft]
        failed: list[FailedAttempt] = []

        while len(replies) <= self._max_corrections and _can_correct(validation):
            problems = [issue.message for issue in validation.issues]
            attempt = FailedAttempt(sql=draft.sql, problems=problems)
            try:
                reply = self._generator.generate(question, [*failed, attempt])
            except AppError as exc:
                # The first answer and its problems are more useful than this error.
                logger.warning("SQL correction stopped: %s", exc.code)
                break
            replies.append(reply)
            if reply.sql == draft.sql:
                break  # The LLM repeated itself, so another try would waste money.
            failed.append(attempt)
            draft = reply
            validation = self._check(draft.sql) if draft.sql else None

        if validation is None:
            status, error_code = "unanswered", None
        elif validation.is_valid:
            status, error_code = "not_run", None
        else:
            status, error_code = "rejected", validation.issues[0].code
        totals = {
            "retrieval_ms": replies[0].retrieval_ms,
            "llm_ms": _total(reply.llm_ms for reply in replies),
            "input_tokens": _total(reply.input_tokens for reply in replies),
            "output_tokens": _total(reply.output_tokens for reply in replies),
        }
        return AnsweredQuestion(
            **{**draft.model_dump(), **totals},
            validation=validation,
            explanation=explain(validation) if validation else [],
            failed_attempts=failed,
            history_id=self._history.add_question(question, draft.sql, status, error_code),
        )

    def check(self, sql: str) -> CheckedSql:
        validation = self._check(sql)
        return CheckedSql(**validation.model_dump(), explanation=explain(validation))

    def _check(self, sql: str) -> ValidationResult:
        """Validate SQL, then let PostgreSQL plan it, which finds mistakes such as comparing
        text with a number. Planning does not run the query."""
        validation = self._validator.validate(sql, self._schema_cache.get())
        if not validation.is_valid:
            return validation
        try:
            self._executor.plan(validation)
        except QueryFailedError as exc:
            issue = ValidationIssue(code="rejected_by_database", message=exc.message)
            return ValidationResult(
                is_valid=False, issues=[issue], validation_ms=validation.validation_ms
            )
        except (AppError, DBAPIError) as exc:
            # An extra check that cannot run must not throw away an answer.
            logger.warning("PostgreSQL could not check the SQL: %s", type(exc).__name__)
        return validation

    def execute(self, sql: str, history_id: int | None = None) -> ExecutedQuery:
        """Validate and run SQL. It is never corrected here: what runs is what was approved."""
        validation = self._validator.validate(sql, self._schema_cache.get())
        try:
            result = self._executor.run(validation)
        except (AppError, DBAPIError) as exc:
            outcome = RunOutcome(
                submitted_sql=sql,
                status="rejected" if isinstance(exc, QueryRejectedError) else "failed",
                error_code=exc.code if isinstance(exc, AppError) else "database_error",
            )
            self._history.add_run(history_id, outcome)
            raise

        outcome = RunOutcome(
            submitted_sql=sql,
            status="succeeded",
            execution_ms=result.execution_ms,
            row_count=result.row_count,
        )
        return ExecutedQuery(
            **result.model_dump(),
            sql=validation.safe_sql,
            explanation=explain(validation),
            validation_ms=validation.validation_ms,
            history_id=self._history.add_run(history_id, outcome),
        )

    def run_again(self, history_id: int) -> ExecutedQuery:
        """Run a saved query. Stored SQL is trusted no more than any other SQL."""
        entry = self._history.get(history_id)
        sql = entry.submitted_sql or entry.generated_sql
        if not sql:
            raise NothingToRunError()
        return self.execute(sql, history_id)


def _can_correct(validation: ValidationResult | None) -> bool:
    return (
        validation is not None
        and not validation.is_valid
        and all(issue.code in CORRECTABLE for issue in validation.issues)
    )


def _total(values: Iterable[float | None]) -> float | None:
    known = [value for value in values if value is not None]
    return round(sum(known), 2) if known else None
