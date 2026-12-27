"""Endpoints that draft, check and run SQL."""

from fastapi import APIRouter

from app.api.dependencies import (
    QueryExecutorDep,
    SchemaCacheDep,
    SqlGeneratorDep,
    SqlValidatorDep,
)
from app.api.schemas import (
    ErrorResponse,
    ExecuteResponse,
    GenerateRequest,
    GenerateResponse,
    SqlRequest,
    ValidateResponse,
)
from app.services.query_explainer import explain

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
    if not query.sql:
        return GenerateResponse(**query.model_dump())
    validation = validator.validate(query.sql, schema_cache.get())
    return GenerateResponse(
        **query.model_dump(), validation=validation, explanation=explain(validation)
    )


@router.post(
    "/validate",
    responses={
        422: {"description": "The request is empty or too long"},
        503: {"model": ErrorResponse, "description": "The database is unavailable"},
    },
)
def validate_sql(
    request: SqlRequest, validator: SqlValidatorDep, schema_cache: SchemaCacheDep
) -> ValidateResponse:
    """Check SQL without executing it.

    Rejected SQL is a normal answer, so it returns 200 with `is_valid` false and the
    reasons in `issues`. When valid, `safe_sql` is the text that would be executed.
    """
    validation = validator.validate(request.sql, schema_cache.get())
    return ValidateResponse(**validation.model_dump(), explanation=explain(validation))


@router.post(
    "/execute",
    responses={
        422: {"model": ErrorResponse, "description": "The SQL was rejected or failed"},
        503: {"model": ErrorResponse, "description": "The database is unavailable"},
        504: {"model": ErrorResponse, "description": "The query took too long"},
    },
)
def execute_sql(
    request: SqlRequest,
    validator: SqlValidatorDep,
    executor: QueryExecutorDep,
    schema_cache: SchemaCacheDep,
) -> ExecuteResponse:
    """Validate SQL, run it and return the rows.

    The SQL is always validated here, even if the caller has validated it before, because
    nothing in a request proves that it was.
    """
    validation = validator.validate(request.sql, schema_cache.get())
    result = executor.run(validation)
    return ExecuteResponse(
        **result.model_dump(),
        sql=validation.safe_sql,
        explanation=explain(validation),
        validation_ms=validation.validation_ms,
    )
