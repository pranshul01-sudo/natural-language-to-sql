"""FastAPI application entry point. Run with: uvicorn app.main:app --reload"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.trustedhost import TrustedHostMiddleware

from app.api.routes import api_router
from app.config import Settings, get_settings
from app.database.connection import Database
from app.database.models import DatabaseSchema
from app.database.schema_cache import SchemaCache
from app.database.schema_inspector import inspect_schema
from app.errors import register_error_handlers
from app.llm.factory import create_provider
from app.llm.provider import LLMProvider
from app.llm.sql_generator import SqlGenerator
from app.repositories.query_history import QueryHistory, create_history_engine
from app.services.query_executor import QueryExecutor
from app.services.query_service import QueryService
from app.services.sql_validator import SqlValidator
from app.version import __version__


def create_app(
    settings: Settings | None = None, llm_provider: LLMProvider | None = None
) -> FastAPI:
    """Build the application. Tests pass their own settings and a fake LLM provider."""
    settings = settings or get_settings()
    database = Database(settings)
    history = QueryHistory(create_history_engine(settings))

    def load_schema() -> DatabaseSchema:
        with database.connect() as connection:
            return inspect_schema(connection, database.name, settings.target_db_schemas)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # The app starts even if the database is down, so it can report the problem.
        yield
        database.close()
        history.close()

    app = FastAPI(
        title=settings.app_name,
        description="Ask a PostgreSQL database questions in plain English.",
        version=__version__,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.database = database
    schema_cache = SchemaCache(load_schema, settings.schema_cache_ttl_seconds)
    app.state.schema_cache = schema_cache
    app.state.query_history = history
    app.state.query_service = QueryService(
        schema_cache=schema_cache,
        generator=SqlGenerator(
            load_schema=schema_cache.get,
            provider=llm_provider or create_provider(settings),
            max_tables=settings.schema_context_max_tables,
        ),
        validator=SqlValidator(max_rows=settings.max_result_rows),
        executor=QueryExecutor(database, max_bytes=settings.max_result_bytes),
        history=history,
        max_corrections=settings.max_sql_corrections,
    )

    # A website can point its own name at 127.0.0.1, and a visitor's browser would then let it
    # read this API as if it were its own (DNS rebinding). The Host header gives that away.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)
    register_error_handlers(app)
    app.include_router(api_router)
    return app


app = create_app()
