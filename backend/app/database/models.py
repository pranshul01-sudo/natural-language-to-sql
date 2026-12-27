"""Structured descriptions of the target database. They hold metadata, never rows."""

from datetime import datetime

from pydantic import BaseModel, computed_field


class DatabaseStatus(BaseModel):
    connected: bool
    database: str
    server_version: str | None = None
    message: str | None = None


class ColumnInfo(BaseModel):
    name: str
    data_type: str
    nullable: bool
    is_primary_key: bool
    enum_values: list[str] | None = None
    comment: str | None = None


class ForeignKeyInfo(BaseModel):
    columns: list[str]
    referred_schema: str
    referred_table: str
    referred_columns: list[str]


class TableInfo(BaseModel):
    schema_name: str
    name: str
    columns: list[ColumnInfo]
    primary_key: list[str]
    foreign_keys: list[ForeignKeyInfo]
    unique_constraints: list[list[str]]


class DatabaseSchema(BaseModel):
    database: str
    tables: list[TableInfo]
    inspected_at: datetime
    inspection_ms: float

    @computed_field
    @property
    def relationships(self) -> list[str]:
        """Foreign keys as text, e.g. public.orders.customer_id -> public.customers.customer_id."""
        return [
            f"{table.schema_name}.{table.name}.{_join(key.columns)} -> "
            f"{key.referred_schema}.{key.referred_table}.{_join(key.referred_columns)}"
            for table in self.tables
            for key in table.foreign_keys
        ]


def _join(columns: list[str]) -> str:
    return columns[0] if len(columns) == 1 else f"({', '.join(columns)})"
