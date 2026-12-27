"""Endpoints that turn questions into SQL. Nothing here executes a query."""

from fastapi import APIRouter

from app.api.dependencies import SqlGeneratorDep
from app.api.schemas import ErrorResponse, GenerateRequest
from app.llm.sql_generator import GeneratedQuery

router = APIRouter(prefix="/query", tags=["query"])


@router.post(
    "/generate",
    responses={
        422: {"description": "Invalid question, or the LLM declined to answer"},
        502: {"model": ErrorResponse, "description": "The LLM returned an unusable reply"},
        503: {"model": ErrorResponse, "description": "The database or the LLM is unavailable"},
    },
)
def generate_sql(request: GenerateRequest, generator: SqlGeneratorDep) -> GeneratedQuery:
    """Draft SQL for a question. The SQL is unvalidated and is not executed.

    Check `outcome`: "sql" has a query, "clarification" needs a more specific question,
    and "unsupported" means the database cannot answer it.
    """
    return generator.generate(request.question)
