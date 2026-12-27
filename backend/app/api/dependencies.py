"""Shared objects that routes ask for by type. create_app() puts them on app.state."""

from typing import Annotated

from fastapi import Depends, Request

from app.config import Settings
from app.database.connection import Database
from app.database.schema_cache import SchemaCache
from app.llm.sql_generator import SqlGenerator


def _settings(request: Request) -> Settings:
    return request.app.state.settings


def _database(request: Request) -> Database:
    return request.app.state.database


def _schema_cache(request: Request) -> SchemaCache:
    return request.app.state.schema_cache


def _sql_generator(request: Request) -> SqlGenerator:
    return request.app.state.sql_generator


SettingsDep = Annotated[Settings, Depends(_settings)]
DatabaseDep = Annotated[Database, Depends(_database)]
SchemaCacheDep = Annotated[SchemaCache, Depends(_schema_cache)]
SqlGeneratorDep = Annotated[SqlGenerator, Depends(_sql_generator)]
