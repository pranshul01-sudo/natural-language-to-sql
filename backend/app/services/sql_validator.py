"""Decides whether SQL may run. It trusts neither the LLM nor the text it is given.

The SQL is parsed into a syntax tree and every node must be on an allowlist. What comes
out is not the original text but new SQL written from the checked tree, so comments and
odd formatting cannot make PostgreSQL see something different from what was checked.

This is one of two layers. PostgreSQL's own permissions are the other.
"""

import logging
import re
import string
import time
from typing import Literal

import sqlglot
from pydantic import BaseModel
from sqlglot import TokenType, exp
from sqlglot.errors import ErrorLevel, OptimizeError, ParseError, SqlglotError
from sqlglot.optimizer.qualify import qualify
from sqlglot.parser import Parser
from sqlglot.schema import MappingSchema

from app.database.models import DatabaseSchema, TableInfo
from app.services.sql_rules import (
    ALLOWED_CAST_TYPES,
    ALLOWED_FUNCTIONS,
    ALLOWED_NODES,
    ALLOWED_STATEMENTS,
    WRITE_NODES,
)

logger = logging.getLogger(__name__)
# SQLGlot warns, with the full SQL, about statements that are about to be rejected anyway.
logging.getLogger("sqlglot").setLevel(logging.ERROR)

DIALECT = "postgres"
MAX_SQL_LENGTH = 10_000
# SQLGlot replaces aliases with what they stand for, which can double the query at each
# step: SELECT 1 AS a, a+a AS b, b+b AS c, ... Without a cap, 300 characters took 12 s.
MAX_EXPANDED_NODES = 5_000

# Names that SQLGlot and PostgreSQL certainly read the same way without quotes.
_PLAIN_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_$]*")
_TYPE_WORDS = Parser.TYPE_TOKENS | {TokenType.INTERVAL}
_ASCII_LOWER = str.maketrans(string.ascii_uppercase, string.ascii_lowercase)

IssueCode = Literal[
    "empty",
    "too_complex",
    "syntax_error",
    "multiple_statements",
    "not_read_only",
    "unsupported_syntax",
    "forbidden_function",
    "forbidden_type",
    "unknown_table",
    "ambiguous_table",
    "unknown_column",
    "unsupported_limit",
    "rejected_by_database",  # added later, when PostgreSQL plans the query
]


class ValidationIssue(BaseModel):
    code: IssueCode
    message: str


class ValidationResult(BaseModel):
    is_valid: bool
    issues: list[ValidationIssue] = []
    # The only text that may be executed. Null when the SQL was rejected.
    safe_sql: str | None = None
    tables: list[str] = []
    row_limit: int | None = None
    # True if the limit is the application's own maximum.
    row_limit_enforced: bool = False
    validation_ms: float = 0


class _Rejected(Exception):
    def __init__(self, *issues: ValidationIssue) -> None:
        self.issues = list(issues)


def _reject(code: IssueCode, message: str) -> _Rejected:
    return _Rejected(ValidationIssue(code=code, message=message))


class SqlValidator:
    def __init__(self, max_rows: int) -> None:
        self._max_rows = max_rows

    def validate(self, sql: str, schema: DatabaseSchema) -> ValidationResult:
        started = time.perf_counter()
        try:
            result = self._validate(sql, schema)
        except _Rejected as rejection:
            result = ValidationResult(is_valid=False, issues=rejection.issues)
        except RecursionError:
            issue = ValidationIssue(code="too_complex", message="The query is nested too deeply.")
            result = ValidationResult(is_valid=False, issues=[issue])
        result.validation_ms = round((time.perf_counter() - started) * 1000, 2)
        return result

    def _validate(self, sql: str, schema: DatabaseSchema) -> ValidationResult:
        tree = _parse_single_query(sql)
        _check_nodes(tree, schema)
        tables = _resolve_tables(tree, schema)
        _check_columns(tree, schema)
        row_limit, enforced = _apply_row_limit(tree, self._max_rows)
        safe_sql = _write(tree)

        # Check the text that will really run, in case writing it changed its meaning.
        rewritten = _parse_single_query(safe_sql)
        _check_nodes(rewritten, schema)
        _resolve_tables(rewritten, schema)

        return ValidationResult(
            is_valid=True,
            safe_sql=safe_sql,
            tables=sorted(tables),
            row_limit=row_limit,
            row_limit_enforced=enforced,
        )


def _parse_single_query(sql: str) -> exp.Expr:
    if len(sql) > MAX_SQL_LENGTH:
        raise _reject("too_complex", f"The query is longer than {MAX_SQL_LENGTH} characters.")
    if "\x00" in sql:
        raise _reject("syntax_error", "The query contains an invalid character.")
    try:
        _reject_misread_casts(sql)
        # A trailing semicolon or comment adds an empty statement, which is harmless.
        statements = [
            statement
            for statement in sqlglot.parse(sql, read=DIALECT)
            if statement is not None and not isinstance(statement, exp.Semicolon)
        ]
    except SqlglotError as exc:
        raise _reject("syntax_error", "The query is not valid PostgreSQL.") from exc

    if not statements:
        raise _reject("empty", "There is no query to check.")
    if len(statements) > 1:
        raise _reject("multiple_statements", "Only one statement is allowed at a time.")
    if not isinstance(statements[0], ALLOWED_STATEMENTS):
        raise _reject("not_read_only", "Only SELECT queries are allowed.")
    _quote_unusual_names(statements[0])
    _replace_fetch_with_limit(statements[0])
    return statements[0]


def _reject_misread_casts(sql: str) -> None:
    """Refuse TIMESTAMP '2025-03-09 14:05'::date, which SQLGlot applies in the wrong order.

    PostgreSQL makes a timestamp and then takes its date. SQLGlot does the opposite, which
    would give a different answer without any error.
    """
    tokens = sqlglot.tokenize(sql, read=DIALECT)
    for before, value, after in zip(tokens, tokens[1:], tokens[2:], strict=False):
        typed = before.token_type in _TYPE_WORDS or before.text.upper() in {"ZONE", "PRECISION"}
        if typed and value.token_type == TokenType.STRING and after.token_type == TokenType.DCOLON:
            raise _reject(
                "unsupported_syntax",
                f"Write CAST({before.text} '...' AS type) instead of {before.text} '...'::type.",
            )


def _fold(name: str) -> str:
    """Lowercase A-Z only, as PostgreSQL does.

    Python's lower() also changes other letters. It turns the Kelvin sign (U+212A) into a
    plain k, which once let a CTE named pg_loc<Kelvin>s hide the system view pg_locks.
    """
    return name.translate(_ASCII_LOWER)


def _quote_unusual_names(tree: exp.Expr) -> None:
    """Quote every name that is not plain ASCII, so there is only one way to read it."""
    for name in tree.find_all(exp.Identifier):
        if not name.args.get("quoted") and not _PLAIN_NAME.fullmatch(name.name):
            name.replace(exp.to_identifier(_fold(name.name), quoted=True))


def _replace_fetch_with_limit(tree: exp.Expr) -> None:
    """FETCH FIRST 5 ROWS ONLY means LIMIT 5. Other forms of FETCH are rejected later."""
    for fetch in list(tree.find_all(exp.Fetch)):
        options = fetch.args.get("limit_options")
        if options and (options.args.get("percent") or options.args.get("with_ties")):
            continue
        fetch.replace(exp.Limit(expression=fetch.args.get("count") or exp.Literal.number(1)))


def _check_nodes(tree: exp.Expr, schema: DatabaseSchema) -> None:
    """Every node must be allowed. Reports all problems, not only the first."""
    enum_types = _enum_types(schema)
    problems: dict[str, ValidationIssue] = {}

    # A user-defined type name holds nodes such as Dot that are not allowed elsewhere.
    for node in tree.walk(prune=lambda n: isinstance(n, exp.DataType)):
        issue = _check_node(node, enum_types)
        if issue:
            problems.setdefault(issue.message, issue)
    if problems:
        raise _Rejected(*problems.values())


def _check_node(node: exp.Expr, enum_types: set[str]) -> ValidationIssue | None:
    if isinstance(node, exp.DataType):
        return _check_type(node, enum_types)
    if isinstance(node, exp.Var) and not _PLAIN_NAME.fullmatch(node.name):
        return ValidationIssue(code="unsupported_syntax", message="A keyword is not valid.")
    if type(node) in ALLOWED_NODES:
        return None
    if isinstance(node, WRITE_NODES):
        return ValidationIssue(
            code="not_read_only",
            message=f"The query must be read-only, but it uses {node.key.upper()}.",
        )
    if isinstance(node, exp.Func):
        name = _function_name(node)
        if name in ALLOWED_FUNCTIONS:
            return None
        return ValidationIssue(
            code="forbidden_function",
            message=f"The function {name or 'used here'} is not allowed.",
        )
    return ValidationIssue(
        code="unsupported_syntax",
        message=f"The query uses unsupported syntax: {type(node).__name__}.",
    )


def _function_name(node: exp.Func) -> str | None:
    """The name PostgreSQL will see, taken from the SQL that this node turns into.

    SQLGlot stores date_trunc as TimestampTrunc, for example, so its class names cannot
    be compared with PostgreSQL's. Quoted names give None and are therefore rejected.
    """
    match = re.match(r"([a-z_][a-z0-9_]*)\(", _fold(_write(node)))
    return match.group(1) if match else None


def _check_type(node: exp.DataType, enum_types: set[str]) -> ValidationIssue | None:
    for part in node.find_all(exp.DataType):
        if part.this in ALLOWED_CAST_TYPES:
            continue
        if part.this == exp.DType.USERDEFINED and _fold(part.sql(DIALECT)) in enum_types:
            continue
        return ValidationIssue(
            code="forbidden_type", message=f"The type {part.sql(DIALECT)} is not allowed."
        )
    return None


def _enum_types(schema: DatabaseSchema) -> set[str]:
    """Enum names as the schema shows them, and with their schema in front."""
    names = set()
    for table in schema.tables:
        for column in table.columns:
            if column.enum_values:
                name = _fold(column.data_type)
                names.add(name)
                if "." not in name:
                    names.add(f"{_fold(table.schema_name)}.{name}")
    return names


def _name(identifier: exp.Expr) -> str:
    """Apply PostgreSQL's rule: names are lowercase unless they are quoted."""
    return identifier.name if identifier.args.get("quoted") else _fold(identifier.name)


def _resolve_tables(tree: exp.Expr, schema: DatabaseSchema) -> set[str]:
    """Check every table and write its schema into the query.

    Naming the schema means PostgreSQL's search_path cannot pick a different table.
    """
    by_name: dict[str, list[TableInfo]] = {}
    for table in schema.tables:
        by_name.setdefault(table.name, []).append(table)
    used: set[str] = set()
    problems: dict[str, ValidationIssue] = {}

    def resolve(node: exp.Table) -> None:
        shown_name = node.sql(DIALECT, comments=False).split(" ")[0]
        matches = by_name.get(_name(node.this), [])
        if node.args.get("db"):
            matches = [t for t in matches if t.schema_name == _name(node.args["db"])]
        # A database name in front is refused. PostgreSQL cannot query across databases.
        if node.args.get("catalog") or not matches:
            # The same message for missing and forbidden tables, so that errors do not
            # reveal which hidden tables exist.
            problems.setdefault(
                shown_name,
                ValidationIssue(
                    code="unknown_table",
                    message=f"The table {shown_name} does not exist or is not available.",
                ),
            )
        elif len(matches) > 1:
            problems.setdefault(
                shown_name,
                ValidationIssue(
                    code="ambiguous_table",
                    message=f"The table {shown_name} exists in several schemas. Name the schema.",
                ),
            )
        else:
            used.add(f"{matches[0].schema_name}.{matches[0].name}")
            node.set("db", exp.to_identifier(matches[0].schema_name))

    def visit(node: exp.Expr, visible_ctes: frozenset[str]) -> None:
        """Follow PostgreSQL's scoping, so a CTE only hides a table where it is visible.

        A simple list of all CTE names would be unsafe. In
          SELECT * FROM secrets WHERE EXISTS (WITH secrets AS (...) SELECT ...)
        the outer secrets is the real table.
        """
        with_clause = node.args.get("with_")
        if with_clause:
            names = [_name(cte.args["alias"].this) for cte in with_clause.expressions]
            if with_clause.args.get("recursive"):
                visible_ctes |= set(names)
            for name, cte in zip(names, with_clause.expressions, strict=True):
                visit(cte, visible_ctes)
                visible_ctes |= {name}

        if isinstance(node, exp.Table) and isinstance(node.this, exp.Identifier):
            is_cte = not node.args.get("db") and _name(node.this) in visible_ctes
            if not is_cte:
                resolve(node)

        for child in node.iter_expressions():
            if child is not with_clause:
                visit(child, visible_ctes)

    visit(tree, frozenset())
    if problems:
        raise _Rejected(*problems.values())
    return used


def _check_columns(tree: exp.Expr, schema: DatabaseSchema) -> None:
    """Report unknown columns early, with a clear message.

    This helps users and is not a safety check: PostgreSQL rejects unknown columns itself.
    """
    columns: dict[str, dict[str, dict[str, str]]] = {}
    for table in schema.tables:
        columns.setdefault(table.schema_name, {})[table.name] = {
            column.name: "text" for column in table.columns
        }
    try:
        qualify(
            tree.copy(),
            dialect=DIALECT,
            schema=MappingSchema(columns, dialect=DIALECT, normalize=False),
            expand_stars=False,
            max_nodes=MAX_EXPANDED_NODES,
        )
    except ParseError as exc:
        raise _reject("too_complex", "The query is too complex.") from exc
    except OptimizeError as exc:
        match = re.search(r"[Cc]olumn:? '?([^'\s]+)", str(exc))
        name = match.group(1) if match else None
        raise _reject(
            "unknown_column",
            f"The column {name} does not exist or is ambiguous."
            if name
            else "A column in the query does not exist or is ambiguous.",
        ) from exc
    except SqlglotError:
        logger.warning("Could not check columns; leaving that to PostgreSQL", exc_info=True)


def _apply_row_limit(tree: exp.Expr, max_rows: int) -> tuple[int, bool]:
    """Make sure the outermost query returns at most max_rows."""
    limit = tree.args.get("limit")
    asked = limit.expression if limit else None
    if isinstance(asked, exp.Literal) and asked.is_int:
        # Exactly the maximum counts as the application's limit, because safe_sql may be
        # sent back to be run, and its added LIMIT must still be recognised.
        if int(asked.name) < max_rows:
            return int(asked.name), False
    elif asked is not None and not isinstance(asked, exp.Null) and asked.name.upper() != "ALL":
        raise _reject("unsupported_limit", "LIMIT must be a plain whole number.")

    tree.set("limit", exp.Limit(expression=exp.Literal.number(max_rows)))
    return max_rows, True


def _write(tree: exp.Expr) -> str:
    """Write SQL from the tree. Comments are dropped, and anything unwritable is an error."""
    try:
        return tree.sql(
            DIALECT, pretty=True, comments=False, unsupported_level=ErrorLevel.RAISE
        )
    except SqlglotError as exc:
        raise _reject("unsupported_syntax", "The query uses unsupported syntax.") from exc
