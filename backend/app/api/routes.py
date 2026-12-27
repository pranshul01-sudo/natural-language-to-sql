"""Top-level API router. Each area of the API has its own router module."""

from fastapi import APIRouter, Depends

from app.api import database_routes, query_routes
from app.api.dependencies import SettingsDep, refuse_cross_site_requests
from app.api.schemas import HealthResponse
from app.version import __version__

api_router = APIRouter(prefix="/api", dependencies=[Depends(refuse_cross_site_requests)])
api_router.include_router(database_routes.router)
api_router.include_router(query_routes.router)


@api_router.get("/health", tags=["system"])
def health_check(settings: SettingsDep) -> HealthResponse:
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
