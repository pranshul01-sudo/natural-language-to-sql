"""Top-level API router. Later phases attach database and query routers here."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.schemas import HealthResponse
from app.config import Settings, get_settings
from app.version import __version__

api_router = APIRouter(prefix="/api")


@api_router.get("/health", response_model=HealthResponse, tags=["system"])
def health_check(settings: Annotated[Settings, Depends(get_settings)]) -> HealthResponse:
    """Report that the API process is running.

    This is a liveness check: it deliberately does not contact PostgreSQL, so a
    database outage cannot be mistaken for the API itself being down.
    """
    return HealthResponse(
        status="ok",
        app_name=settings.app_name,
        version=__version__,
        environment=settings.app_env,
    )
