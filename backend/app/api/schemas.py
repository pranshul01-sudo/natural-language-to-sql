"""Pydantic models for API requests, and for responses that no service defines."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from app.services.sql_validator import MAX_SQL_LENGTH

# PostgreSQL's integer range. Larger ids cannot exist.
HistoryId = Annotated[int, Field(ge=1, le=2**31 - 1)]


class HealthResponse(BaseModel):
    status: Literal["ok"]
    app_name: str
    version: str
    environment: str


class ErrorResponse(BaseModel):
    detail: str
    code: str


class GenerateRequest(BaseModel):
    # The upper limit bounds what one request can cost.
    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)
    ]


class ValidateRequest(BaseModel):
    sql: Annotated[str, StringConstraints(min_length=1, max_length=MAX_SQL_LENGTH)]


class ExecuteRequest(ValidateRequest):
    # The id from /generate, so that the run is saved with its question.
    history_id: HistoryId | None = None
