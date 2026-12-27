"""Stores what was asked and what happened. It never stores the rows a query returned."""

import logging
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, field_validator
from sqlalchemy import (
    URL,
    Column,
    DateTime,
    Engine,
    Float,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
    insert,
    select,
    update,
)
from sqlalchemy.exc import IntegrityError, ProgrammingError, SQLAlchemyError
from sqlalchemy.schema import CreateTable

from app.config import Settings
from app.errors import HistoryNotFoundError, HistoryUnavailableError

logger = logging.getLogger(__name__)

Status = Literal[
    "not_run",  # valid SQL that nobody has run yet
    "succeeded",
    "failed",  # PostgreSQL could not run it
    "rejected",  # validation refused it, so it was not run
    "unanswered",  # the LLM asked a question back or could not answer
]

_table = Table(
    "query_history",
    MetaData(),
    Column("id", Integer, primary_key=True),
    # Null when SQL was run without asking a question first.
    Column("question", Text),
    Column("generated_sql", Text),
    # The SQL sent to be run. It differs from generated_sql if the user edited it.
    Column("submitted_sql", Text),
    Column("status", String(20), nullable=False),
    Column("error_code", String(50)),
    Column("execution_ms", Float),
    Column("row_count", Integer),
    Column("created_at", DateTime(timezone=True), nullable=False),
)


class HistoryEntry(BaseModel):
    id: int
    question: str | None
    generated_sql: str | None
    submitted_sql: str | None
    status: Status
    error_code: str | None
    execution_ms: float | None
    row_count: int | None
    created_at: datetime

    @field_validator("created_at")
    @classmethod
    def use_utc(cls, value: datetime) -> datetime:
        return value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)


class HistoryPage(BaseModel):
    entries: list[HistoryEntry]
    # Pass this as before_id to get the next, older page. Null on the last page.
    next_before_id: int | None


class RunOutcome(BaseModel):
    submitted_sql: str
    status: Status
    error_code: str | None = None
    execution_ms: float | None = None
    row_count: int | None = None


def create_history_engine(settings: Settings) -> Engine:
    """The application database. Its role can write here and cannot open the target database."""
    return create_engine(
        URL.create(
            "postgresql+psycopg",
            username=settings.app_db_user,
            password=settings.app_db_password.get_secret_value(),
            host=settings.app_db_host,
            port=settings.app_db_port,
            database=settings.app_db_name,
        ),
        pool_size=5,
        max_overflow=0,
        # Short, because history is an extra that must not keep a user waiting.
        pool_timeout=2,
        pool_pre_ping=True,
        hide_parameters=True,
        connect_args={
            "connect_timeout": 2,
            "application_name": "nl2sql-history",
            "options": "-c statement_timeout=3000",
        },
    )


class QueryHistory:
    """Saving never raises: a query must not fail because its history could not be kept.

    Reading does raise, because then the history is what the user asked for.
    """

    def __init__(self, engine: Engine) -> None:
        self._engine = engine
        self._table_ready = False

    def add_question(
        self, question: str, sql: str | None, status: Status, error_code: str | None = None
    ) -> int | None:
        """Save a question and its generated SQL. Returns the new id, or None if not saved."""
        values = {"question": question, "generated_sql": sql, "status": status}
        return self._save(None, {**values, "error_code": error_code})

    def add_run(self, history_id: int | None, outcome: RunOutcome) -> int | None:
        """Save what happened when SQL was run.

        The first run completes the entry of its question. Later runs add new entries, so
        an old result is never overwritten.
        """
        return self._save(history_id, outcome.model_dump())

    def _save(self, history_id: int | None, values: dict) -> int | None:
        try:
            self._create_table_once()
            with self._engine.begin() as connection:
                if history_id is not None:
                    # One statement checks and claims the entry, so of two runs at the same
                    # time only one can complete it.
                    claimed = connection.execute(
                        update(_table)
                        .where(_table.c.id == history_id, _table.c.status == "not_run")
                        .values(values)
                    )
                    if claimed.rowcount:
                        return history_id
                    original = connection.execute(
                        select(_table.c.question, _table.c.generated_sql).where(
                            _table.c.id == history_id
                        )
                    ).first()
                    values = {**(original._mapping if original else {}), **values}
                return connection.execute(
                    insert(_table).values(created_at=datetime.now(UTC), **values)
                ).inserted_primary_key[0]
        except SQLAlchemyError as exc:
            # The type only: the message could quote the question or the SQL.
            logger.warning("Query history was not saved: %s", type(exc).__name__)
            return None

    def get(self, history_id: int) -> HistoryEntry:
        rows = self._read(select(_table).where(_table.c.id == history_id))
        if not rows:
            raise HistoryNotFoundError()
        return rows[0]

    def list(self, limit: int, before_id: int | None = None) -> HistoryPage:
        """Newest first. Paging by id stays correct while new entries are being added."""
        query = select(_table).order_by(_table.c.id.desc()).limit(limit + 1)
        if before_id is not None:
            query = query.where(_table.c.id < before_id)
        rows = self._read(query)
        entries = rows[:limit]
        return HistoryPage(
            entries=entries, next_before_id=entries[-1].id if len(rows) > limit else None
        )

    def _read(self, query) -> list[HistoryEntry]:
        try:
            self._create_table_once()
            with self._engine.connect() as connection:
                rows = connection.execute(query).mappings().all()
        except SQLAlchemyError as exc:
            logger.warning("Query history could not be read: %s", type(exc).__name__)
            raise HistoryUnavailableError() from exc
        return [HistoryEntry(**row) for row in rows]

    def _create_table_once(self) -> None:
        # Done on first use and not at startup, so the app can start without this database.
        # There is no lock, because during an outage requests would queue up behind it.
        if self._table_ready:
            return
        try:
            self._create_table()
        except (IntegrityError, ProgrammingError):
            # Usually another worker created it at the same moment, and now it exists.
            # If something else is wrong, this fails again.
            self._create_table()
        self._table_ready = True

    def _create_table(self) -> None:
        with self._engine.begin() as connection:
            connection.execute(CreateTable(_table, if_not_exists=True))

    def close(self) -> None:
        self._engine.dispose()
