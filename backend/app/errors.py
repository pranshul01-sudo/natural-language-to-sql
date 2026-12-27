"""Application errors and how they become safe JSON responses."""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

logger = logging.getLogger(__name__)


class AppError(Exception):
    """An expected failure whose message is safe to show to users."""

    status_code = 500
    code = "internal_error"
    message = "Something went wrong."

    def __init__(self, message: str | None = None) -> None:
        self.message = message or self.message
        super().__init__(self.message)


class CrossSiteRequestError(AppError):
    status_code = 403
    code = "cross_site_request"
    message = "Requests from other websites are not allowed."


class DatabaseUnavailableError(AppError):
    status_code = 503
    code = "database_unavailable"
    message = (
        "Could not connect to the database. Check that it is running and that "
        "the TARGET_DB_* settings are correct."
    )


class DatabaseBusyError(AppError):
    status_code = 503
    code = "database_busy"
    message = "The database is busy with other queries. Try again in a few seconds."


class LLMConfigurationError(AppError):
    status_code = 503
    code = "llm_not_configured"
    message = (
        "The LLM provider has no credentials. Set ANTHROPIC_API_KEY in .env, or use "
        "LLM_PROVIDER=mock."
    )


class LLMRateLimitError(AppError):
    status_code = 503
    code = "llm_rate_limited"
    message = "The LLM provider's rate or spending limit was reached. Try again later."


class LLMUnavailableError(AppError):
    status_code = 503
    code = "llm_unavailable"
    message = "The LLM provider could not be reached or is overloaded. Try again shortly."


class LLMRefusedError(AppError):
    status_code = 422
    code = "llm_refused"
    message = "The LLM declined to answer this question. Try rewording it."


class LLMResponseError(AppError):
    status_code = 502
    code = "llm_invalid_response"
    message = "The LLM returned a reply that could not be used. Try again."


class QueryRejectedError(AppError):
    status_code = 422
    code = "query_rejected"

    def __init__(self, reasons: str) -> None:
        super().__init__(f"The query was not run because it failed validation. {reasons}")


class QueryFailedError(AppError):
    status_code = 422
    code = "query_failed"
    message = "PostgreSQL could not run the query."


class QueryTimeoutError(AppError):
    status_code = 504
    code = "query_timeout"
    message = "The query took too long and was stopped. Try narrowing the question."


class QueryTooExpensiveError(AppError):
    status_code = 422
    code = "query_too_expensive"
    message = "The query needs too much memory or disk space. Try narrowing the question."


class ResultTooLargeError(AppError):
    status_code = 422
    code = "result_too_large"
    message = "The result is too large to return. Ask for fewer rows or columns."


class HistoryUnavailableError(AppError):
    status_code = 503
    code = "history_unavailable"
    message = "The query history is unavailable. Check the APP_DB_* settings."


class HistoryNotFoundError(AppError):
    status_code = 404
    code = "history_not_found"
    message = "There is no query with this id in the history."


class NothingToRunError(AppError):
    status_code = 422
    code = "nothing_to_run"
    message = "This question has no SQL to run."


def _error_response(status_code: int, code: str, message: str) -> JSONResponse:
    # "detail" matches FastAPI's own errors, so clients read one field everywhere.
    return JSONResponse(status_code=status_code, content={"detail": message, "code": code})


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return _error_response(exc.status_code, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    def handle_bad_request(request: Request, exc: RequestValidationError) -> JSONResponse:
        # FastAPI also repeats the input, which crashes if the input is not valid Unicode.
        problems = [{key: error[key] for key in ("type", "loc", "msg")} for error in exc.errors()]
        return JSONResponse(status_code=422, content={"detail": problems})

    @app.exception_handler(SQLAlchemyError)
    def handle_database_error(request: Request, exc: SQLAlchemyError) -> JSONResponse:
        # The full error can contain SQL and table names: log it, never return it.
        logger.error("Database error on %s", request.url.path, exc_info=exc)
        return _error_response(500, "database_error", "The database reported an error.")
