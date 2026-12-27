"""Application errors and how they become safe JSON responses."""

import logging

from fastapi import FastAPI, Request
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


class DatabaseUnavailableError(AppError):
    status_code = 503
    code = "database_unavailable"
    message = (
        "Could not connect to the database. Check that it is running and that "
        "the TARGET_DB_* settings are correct."
    )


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


def _error_response(status_code: int, code: str, message: str) -> JSONResponse:
    # "detail" matches FastAPI's own errors, so clients read one field everywhere.
    return JSONResponse(status_code=status_code, content={"detail": message, "code": code})


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return _error_response(exc.status_code, exc.code, exc.message)

    @app.exception_handler(SQLAlchemyError)
    def handle_database_error(request: Request, exc: SQLAlchemyError) -> JSONResponse:
        # The full error can contain SQL and table names: log it, never return it.
        logger.error("Database error on %s", request.url.path, exc_info=exc)
        return _error_response(500, "database_error", "The database reported an error.")
