"""Reads the structure of the target database from PostgreSQL's catalogs."""

import time
from datetime import UTC, datetime

from sqlalchemy import Connection, inspect, text
from sqlalchemy.dialects import postgresql
from sqlalchemy.types import NullType, TypeEngine

from app.database.models import ColumnInfo, DatabaseSchema, ForeignKeyInfo, TableInfo

# The catalogs list every table, including ones this role cannot read. Those must
# stay hidden: the LLM should never learn about data the user may not query.
_READABLE_TABLES = text("""
    SELECT n.nspname, c.relname
    FROM pg_catalog.pg_class AS c
    JOIN pg_catalog.pg_namespace AS n ON n.oid = c.relnamespace
    WHERE n.nspname = ANY(:schemas)
      AND c.relkind IN ('r', 'p')
      AND has_schema_privilege(n.oid, 'USAGE')
      AND has_table_privilege(c.oid, 'SELECT')
""")


def inspect_schema(
    connection: Connection, database_name: str, schemas: list[str]
) -> DatabaseSchema:
    """Describe every readable table in the given schemas."""
    started = time.perf_counter()
    readable = {
        (schema, table)
        for schema, table in connection.execute(_READABLE_TABLES, {"schemas": schemas})
    }

    inspector = inspect(connection)
    tables: list[TableInfo] = []
    for schema in schemas:
        # get_multi_* fetches a whole schema per query instead of one query per table.
        columns = inspector.get_multi_columns(schema=schema)
        primary_keys = inspector.get_multi_pk_constraint(schema=schema)
        foreign_keys = inspector.get_multi_foreign_keys(schema=schema)
        uniques = inspector.get_multi_unique_constraints(schema=schema)

        for key in sorted(readable & columns.keys()):
            primary_key = list(primary_keys[key]["constrained_columns"])
            tables.append(
                TableInfo(
                    schema_name=schema,
                    name=key[1],
                    columns=[_describe_column(c, primary_key) for c in columns[key]],
                    primary_key=primary_key,
                    foreign_keys=_describe_foreign_keys(
                        foreign_keys.get(key, []), readable, inspector.default_schema_name
                    ),
                    unique_constraints=[u["column_names"] for u in uniques.get(key, [])],
                )
            )

    return DatabaseSchema(
        database=database_name,
        tables=tables,
        inspected_at=datetime.now(UTC),
        inspection_ms=round((time.perf_counter() - started) * 1000, 1),
    )


def _describe_column(column: dict, primary_key: list[str]) -> ColumnInfo:
    return ColumnInfo(
        name=column["name"],
        data_type=_type_name(column["type"]),
        nullable=column["nullable"],
        is_primary_key=column["name"] in primary_key,
        enum_values=getattr(column["type"], "enums", None),
        comment=column.get("comment"),
    )


def _type_name(column_type: TypeEngine) -> str:
    # SQLAlchemy uses NullType for types it does not recognise.
    if isinstance(column_type, NullType):
        return "UNKNOWN"
    # Plain str() would describe an enum as VARCHAR instead of by its real name.
    return column_type.compile(dialect=postgresql.dialect())


def _describe_foreign_keys(
    foreign_keys: list[dict], readable: set[tuple[str, str]], default_schema: str
) -> list[ForeignKeyInfo]:
    described = []
    for key in foreign_keys:
        # SQLAlchemy leaves the schema empty when it is the connection's default.
        referred_schema = key["referred_schema"] or default_schema
        if (referred_schema, key["referred_table"]) in readable:
            described.append(
                ForeignKeyInfo(
                    columns=key["constrained_columns"],
                    referred_schema=referred_schema,
                    referred_table=key["referred_table"],
                    referred_columns=key["referred_columns"],
                )
            )
    return described
