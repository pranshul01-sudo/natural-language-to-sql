"""Endpoints for the target database's connection and structure."""

from fastapi import APIRouter

from app.api.dependencies import DatabaseDep, SchemaCacheDep
from app.api.schemas import ErrorResponse
from app.database.models import DatabaseSchema, DatabaseStatus
from app.errors import DatabaseUnavailableError

UNAVAILABLE = {503: {"model": ErrorResponse, "description": "Database unavailable"}}

router = APIRouter(prefix="/database", tags=["database"])


@router.get("/status")
def database_status(database: DatabaseDep) -> DatabaseStatus:
    """Report whether the database is reachable. Being offline is a normal answer (200)."""
    try:
        return database.check()
    except DatabaseUnavailableError as exc:
        return DatabaseStatus(connected=False, database=database.name, message=exc.message)


@router.post("/connect", responses=UNAVAILABLE)
def connect_database(database: DatabaseDep, schema_cache: SchemaCacheDep) -> DatabaseStatus:
    """Reconnect using the server's settings and reload the schema.

    It takes no host or password: accepting them from a browser would let anyone
    who can reach the API point the server at other machines.
    """
    database.close()
    status = database.check()
    schema_cache.get(refresh=True)
    return status


@router.get("/schema", responses=UNAVAILABLE)
def database_schema(schema_cache: SchemaCacheDep, refresh: bool = False) -> DatabaseSchema:
    """Return tables, columns, keys and relationships. Use refresh=true after a change."""
    return schema_cache.get(refresh=refresh)
