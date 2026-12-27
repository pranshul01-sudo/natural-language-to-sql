"""Shared objects that routes ask for by type. create_app() puts them on app.state."""

from typing import Annotated

from fastapi import Depends, Request

from app.config import Settings
from app.database.connection import Database
from app.database.schema_cache import SchemaCache
from app.errors import CrossSiteRequestError
from app.repositories.query_history import QueryHistory
from app.services.query_service import QueryService


def refuse_cross_site_requests(request: Request) -> None:
    """Stop other websites from making a visitor's browser run queries here.

    Browsers add this header themselves and a page cannot change it. Programs that are not
    browsers do not send it. Links use GET, which changes nothing, so they still work.
    """
    if request.method != "GET" and request.headers.get("sec-fetch-site") == "cross-site":
        raise CrossSiteRequestError()


def _settings(request: Request) -> Settings:
    return request.app.state.settings


def _database(request: Request) -> Database:
    return request.app.state.database


def _schema_cache(request: Request) -> SchemaCache:
    return request.app.state.schema_cache


def _query_history(request: Request) -> QueryHistory:
    return request.app.state.query_history


def _query_service(request: Request) -> QueryService:
    return request.app.state.query_service


SettingsDep = Annotated[Settings, Depends(_settings)]
DatabaseDep = Annotated[Database, Depends(_database)]
SchemaCacheDep = Annotated[SchemaCache, Depends(_schema_cache)]
QueryHistoryDep = Annotated[QueryHistory, Depends(_query_history)]
QueryServiceDep = Annotated[QueryService, Depends(_query_service)]
