"""Endpoints that draft and check SQL. Nothing here executes a query."""

from fastapi import APIRouter

from app.api.dependencies import SchemaCacheDep, SqlGeneratorDep, SqlValidatorDep
from app.api.schemas import ErrorResponse, GenerateRequest, GenerateResponse, ValidateRequest
from app.services.sql_validator import ValidationResult

router = APIRouter(prefix="/query", tags=["query"])


@router.post(
    "/generate",
    responses={
        422: {"description": "Invalid question, or the LLM declined to answer"},
        502: {"model": ErrorResponse, "description": "The LLM returned an unusable reply"},
        503: {"model": ErrorResponse, "description": "The database or the LLM is unavailable"},
    },
)
def generate_sql(
    request: GenerateRequest,
    generator: SqlGeneratorDep,
    validator: SqlValidatorDep,
    schema_cache: SchemaCacheDep,
) -> GenerateResponse:
    """Draft SQL for a question and check it. The SQL is not executed.

    Check `outcome`: "sql" has a query, "clarification" needs a more specific question,
    and "unsupported" means the database cannot answer it. A query is usable only if
    `validation.is_valid` is true.
    """
    query = generator.generate(request.question)
    validation = validator.validate(query.sql, schema_cache.get()) if query.sql else None
    return GenerateResponse(**query.model_dump(), validation=validation)


@router.post(
    "/validate",
    responses={
        422: {"description": "The request is empty or too long"},
        503: {"model": ErrorResponse, "description": "The database is unavailable"},
    },
)
def validate_sql(
    request: ValidateRequest, validator: SqlValidatorDep, schema_cache: SchemaCacheDep
) -> ValidationResult:
    """Check SQL without executing it.

    Rejected SQL is a normal answer, so it returns 200 with `is_valid` false and the
    reasons in `issues`. When valid, `safe_sql` is the text that would be executed.
    """
    return validator.validate(request.sql, schema_cache.get())
