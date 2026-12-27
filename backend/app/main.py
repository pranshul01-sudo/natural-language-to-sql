"""FastAPI application entry point. Run with: uvicorn app.main:app --reload"""

from fastapi import FastAPI

from app.api.routes import api_router
from app.config import get_settings
from app.version import __version__


def create_app() -> FastAPI:
    """Build the application. A factory lets each test create its own instance."""
    app = FastAPI(
        title=get_settings().app_name,
        description="Ask a PostgreSQL database questions in plain English.",
        version=__version__,
    )
    app.include_router(api_router)
    return app


app = create_app()
