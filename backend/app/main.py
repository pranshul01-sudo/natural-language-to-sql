"""FastAPI application entry point. Run with: uvicorn app.main:app --reload"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.routes import api_router
from app.config import Settings, get_settings
from app.database.connection import Database
from app.database.models import DatabaseSchema
from app.database.schema_cache import SchemaCache
from app.database.schema_inspector import inspect_schema
from app.errors import register_error_handlers
from app.version import __version__


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the application. Tests pass their own settings."""
    settings = settings or get_settings()
    database = Database(settings)

    def load_schema() -> DatabaseSchema:
        with database.connect() as connection:
            return inspect_schema(connection, database.name, settings.target_db_schemas)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # The app starts even if the database is down, so it can report the problem.
        yield
        database.close()

    app = FastAPI(
        title=settings.app_name,
        description="Ask a PostgreSQL database questions in plain English.",
        version=__version__,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.database = database
    app.state.schema_cache = SchemaCache(load_schema, settings.schema_cache_ttl_seconds)

    register_error_handlers(app)
    app.include_router(api_router)
    return app


app = create_app()
