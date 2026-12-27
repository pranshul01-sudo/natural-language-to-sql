"""Runs the steps from question to draft SQL, and times them separately."""

import time
from collections.abc import Callable
from typing import Literal

from pydantic import BaseModel

from app.database.models import DatabaseSchema
from app.llm.prompt_builder import FailedAttempt, build_prompt
from app.llm.provider import LLMProvider
from app.services.schema_retrieval import Reason, SelectedTable, select_tables


class UsedTable(BaseModel):
    schema_name: str
    name: str
    reason: Reason


class GeneratedQuery(BaseModel):
    """The result of generation. The SQL is only a draft and must not be run."""

    question: str
    outcome: Literal["sql", "clarification", "unsupported"]
    sql: str | None = None
    message: str | None = None
    tables: list[UsedTable]
    provider: str
    model: str | None = None
    retrieval_ms: float
    llm_ms: float | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None


class SqlGenerator:
    def __init__(
        self,
        load_schema: Callable[[], DatabaseSchema],
        provider: LLMProvider,
        max_tables: int,
    ) -> None:
        self._load_schema = load_schema
        self._provider = provider
        self._max_tables = max_tables

    def generate(
        self, question: str, failed_attempts: list[FailedAttempt] | None = None
    ) -> GeneratedQuery:
        schema = self._load_schema()

        started = time.perf_counter()
        selected = select_tables(schema, question, self._max_tables)
        retrieval_ms = _elapsed_ms(started)

        if not selected:
            # Asking the user costs nothing. Sending a huge, unrelated schema does.
            return GeneratedQuery(
                question=question,
                outcome="clarification",
                message=_nothing_matched(schema),
                tables=[],
                provider=self._provider.name,
                retrieval_ms=retrieval_ms,
            )

        prompt = build_prompt(question, [item.table for item in selected], failed_attempts)
        started = time.perf_counter()
        reply = self._provider.generate_sql(prompt)

        return GeneratedQuery(
            question=question,
            outcome=reply.draft.outcome,
            sql=reply.draft.sql,
            message=reply.draft.message,
            tables=[_used_table(item) for item in selected],
            provider=self._provider.name,
            model=reply.model,
            retrieval_ms=retrieval_ms,
            llm_ms=_elapsed_ms(started),
            input_tokens=reply.input_tokens,
            output_tokens=reply.output_tokens,
        )


def _used_table(item: SelectedTable) -> UsedTable:
    return UsedTable(
        schema_name=item.table.schema_name, name=item.table.name, reason=item.reason
    )


def _nothing_matched(schema: DatabaseSchema) -> str:
    if not schema.tables:
        return "The database has no tables that this application can read."
    examples = ", ".join(table.name for table in schema.tables[:5])
    return (
        "I could not match your question to any table. Try naming what you are asking "
        f"about. Some of the tables are: {examples}."
    )


def _elapsed_ms(started: float) -> float:
    return round((time.perf_counter() - started) * 1000, 2)
