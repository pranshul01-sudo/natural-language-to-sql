"""Runs validated SQL and turns the result into JSON-friendly data."""

import logging
import math
import time
from decimal import Decimal
from typing import Any, Literal

from psycopg import postgres
from pydantic import BaseModel
from sqlalchemy.exc import DBAPIError

from app.database.connection import Database
from app.errors import (
    AppError,
    DatabaseUnavailableError,
    QueryFailedError,
    QueryRejectedError,
    QueryTimeoutError,
    QueryTooExpensiveError,
    ResultTooLargeError,
)
from app.services.sql_validator import ValidationResult

logger = logging.getLogger(__name__)

ColumnKind = Literal["number", "date", "boolean", "text"]


def _type_codes(*names: str) -> set[int]:
    return {postgres.types[name].oid for name in names}


_KINDS: list[tuple[ColumnKind, set[int]]] = [
    ("number", _type_codes("int2", "int4", "int8", "numeric", "float4", "float8")),
    ("date", _type_codes("date", "timestamp", "timestamptz")),
    ("boolean", _type_codes("bool")),
]

# JavaScript cannot hold every whole number above this exactly.
MAX_SAFE_NUMBER = 2**53 - 1

# Row limits do not limit size: a single STRING_AGG value can reach hundreds of megabytes.
# So PostgreSQL measures the finished result and sends the rows only if they are small
# enough. "bytes" is 0 only when there are no rows, because even an empty row is "()".
# The rows keep their order, because one size row is joined to them in a single pass.
_SIZE_GUARD = """\
WITH nl2sql_result AS MATERIALIZED (
{sql}
), nl2sql_size AS (
  SELECT COALESCE(SUM(OCTET_LENGTH((nl2sql_result.*)::text)), 0) AS bytes FROM nl2sql_result
)
SELECT nl2sql_size.bytes, nl2sql_result.*
FROM nl2sql_size LEFT JOIN nl2sql_result ON nl2sql_size.bytes <= {max_bytes}"""


class ResultColumn(BaseModel):
    name: str
    # Tells the interface how to align, sort and chart the column.
    kind: ColumnKind


class QueryResult(BaseModel):
    columns: list[ResultColumn]
    # Lists, not objects, because two columns may have the same name.
    rows: list[list[Any]]
    row_count: int
    # True when the application's own row limit was reached, so rows may be missing.
    may_have_more_rows: bool
    execution_ms: float


class QueryExecutor:
    def __init__(self, database: Database, max_bytes: int) -> None:
        self._database = database
        self._max_bytes = max_bytes

    def plan(self, query: ValidationResult) -> None:
        """Let PostgreSQL check a query without running it. Raises if it finds a mistake."""
        if not query.is_valid or not query.safe_sql:
            raise QueryRejectedError(" ".join(issue.message for issue in query.issues))
        with self._database.connect() as connection:
            try:
                connection.exec_driver_sql(
                    f"EXPLAIN {query.safe_sql}", execution_options={"no_parameters": True}
                )
            except DBAPIError as exc:
                raise _translate(exc) from exc

    def run(self, query: ValidationResult) -> QueryResult:
        """Run a query that passed validation.

        It takes the validator's result and not a string, so that SQL cannot reach the
        database without having been checked.
        """
        if not query.is_valid or not query.safe_sql:
            raise QueryRejectedError(" ".join(issue.message for issue in query.issues))
        sql = _SIZE_GUARD.format(sql=query.safe_sql, max_bytes=self._max_bytes)

        with self._database.connect() as connection:
            started = time.perf_counter()
            try:
                # no_parameters: otherwise a % in LIKE '%x%' is read as a placeholder.
                cursor = connection.exec_driver_sql(
                    sql, execution_options={"no_parameters": True}
                )
                description = cursor.cursor.description[1:]
                fetched = cursor.fetchall()
            except DBAPIError as exc:
                raise _translate(exc) from exc
            execution_ms = round((time.perf_counter() - started) * 1000, 2)

        size = fetched[0][0]
        if size > self._max_bytes:
            raise ResultTooLargeError()
        rows = [[to_json_value(value) for value in row[1:]] for row in fetched if size]
        return QueryResult(
            columns=[ResultColumn(name=c.name, kind=_kind(c.type_code)) for c in description],
            rows=rows,
            row_count=len(rows),
            may_have_more_rows=query.row_limit_enforced and len(rows) == query.row_limit,
            execution_ms=execution_ms,
        )


def _kind(type_code: int) -> ColumnKind:
    return next((kind for kind, codes in _KINDS if type_code in codes), "text")


def to_json_value(value: Any) -> Any:
    """Convert one database value to something JSON and JavaScript can represent.

    Dates and intervals already arrive as PostgreSQL's own text; see connection.py.
    """
    if value is None or isinstance(value, (bool, str)):
        return value
    if isinstance(value, int):
        return value if abs(value) <= MAX_SAFE_NUMBER else str(value)
    if isinstance(value, Decimal):
        # Decimals become ordinary numbers with about 16 digits, enough for averages and
        # money. Larger ones stay text, because rounding would change whole digits.
        if value.is_finite() and abs(value) <= MAX_SAFE_NUMBER:
            return float(value)
        return str(value)
    if isinstance(value, float):
        return value if math.isfinite(value) else str(value)  # JSON has no NaN
    if isinstance(value, list):
        return [to_json_value(item) for item in value]
    if isinstance(value, dict):
        return {key: to_json_value(item) for key, item in value.items()}
    return str(value)


def _translate(error: DBAPIError) -> AppError | DBAPIError:
    """Turn a database error into one that is safe to show.

    PostgreSQL's message is passed on only when it describes the query. Errors about data
    can quote the data itself, such as: invalid input syntax for type integer: "Asha Rao".
    """
    code = getattr(error.orig, "sqlstate", None) or ""
    logger.info("Query failed with SQLSTATE %s", code or "none")

    if code == "57014":  # query_canceled, which is how a statement timeout is reported
        return QueryTimeoutError()
    if code in {"53200", "53400", "54000"}:  # out of memory, over disk limit, value too big
        return QueryTooExpensiveError()
    if error.connection_invalidated or code[:2] in {"08", "53", "57"}:
        return DatabaseUnavailableError()
    if code == "22012":
        return QueryFailedError("The query divides by zero.")
    if code[:2] == "22":
        return QueryFailedError("A value in the data could not be converted or is out of range.")
    if code[:2] in {"21", "42"} and code != "42501":  # 42501 would name forbidden objects
        return QueryFailedError(f"PostgreSQL rejected the query: {error.orig.diag.message_primary}.")
    return error
