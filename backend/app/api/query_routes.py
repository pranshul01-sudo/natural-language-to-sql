"""Endpoints that draft, check and run SQL, and show earlier queries."""

from typing import Annotated

from fastapi import APIRouter, Path, Query

from app.api.dependencies import QueryHistoryDep, QueryServiceDep
from app.api.schemas import (
    ErrorResponse,
    ExecuteRequest,
    GenerateRequest,
    HistoryId,
    ValidateRequest,
)
from app.repositories.query_history import HistoryEntry, HistoryPage
from app.services.query_service import AnsweredQuestion, CheckedSql, ExecutedQuery

router = APIRouter(prefix="/query", tags=["query"])

_RUN_ERRORS = {
    422: {"model": ErrorResponse, "description": "The SQL was rejected or failed"},
    503: {"model": ErrorResponse, "description": "A database is unavailable"},
    504: {"model": ErrorResponse, "description": "The query took too long"},
}
_NOT_FOUND = {404: {"model": ErrorResponse, "description": "No such query in the history"}}


@router.post(
    "/generate",
    responses={
        422: {"description": "Invalid question, or the LLM declined to answer"},
        502: {"model": ErrorResponse, "description": "The LLM returned an unusable reply"},
        503: {"model": ErrorResponse, "description": "The database or the LLM is unavailable"},
    },
)
def generate_sql(request: GenerateRequest, service: QueryServiceDep) -> AnsweredQuestion:
    """Draft SQL for a question and check it. The SQL is not executed.

    Check `outcome`: "sql" has a query, "clarification" needs a more specific question,
    and "unsupported" means the database cannot answer it. A query is usable only if
    `validation.is_valid` is true. If the first draft was wrong, `failed_attempts` shows it.
    """
    return service.answer(request.question)


@router.post(
    "/validate",
    responses={
        422: {"description": "The request is empty or too long"},
        503: {"model": ErrorResponse, "description": "The database is unavailable"},
    },
)
def validate_sql(request: ValidateRequest, service: QueryServiceDep) -> CheckedSql:
    """Check SQL without executing it.

    Rejected SQL is a normal answer, so it returns 200 with `is_valid` false and the
    reasons in `issues`. When valid, `safe_sql` is the text that would be executed.
    """
    return service.check(request.sql)


@router.post("/execute", responses=_RUN_ERRORS)
def execute_sql(request: ExecuteRequest, service: QueryServiceDep) -> ExecutedQuery:
    """Validate SQL, run it and return the rows.

    The SQL is always validated here, even if the caller has validated it before, because
    nothing in a request proves that it was.
    """
    return service.execute(request.sql, request.history_id)


@router.get(
    "/history",
    responses={503: {"model": ErrorResponse, "description": "The history is unavailable"}},
)
def list_history(
    history: QueryHistoryDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    before_id: Annotated[HistoryId | None, Query()] = None,
) -> HistoryPage:
    """Earlier queries, newest first. The rows they returned are not stored."""
    return history.list(limit, before_id)


@router.get(
    "/history/{history_id}",
    responses=_NOT_FOUND
    | {503: {"model": ErrorResponse, "description": "The history is unavailable"}},
)
def get_history_entry(
    history_id: Annotated[HistoryId, Path()], history: QueryHistoryDep
) -> HistoryEntry:
    return history.get(history_id)


@router.post("/history/{history_id}/run", responses=_NOT_FOUND | _RUN_ERRORS)
def run_history_entry(
    history_id: Annotated[HistoryId, Path()], service: QueryServiceDep
) -> ExecutedQuery:
    """Validate a saved query again and run it. The result is saved as a new entry."""
    return service.run_again(history_id)
