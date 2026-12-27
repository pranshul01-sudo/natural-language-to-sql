"""Pydantic models that define the shape of API requests and responses."""

from typing import Annotated, Literal

from pydantic import BaseModel, StringConstraints

from app.llm.sql_generator import GeneratedQuery
from app.services.sql_validator import MAX_SQL_LENGTH, ValidationResult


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


class GenerateResponse(GeneratedQuery):
    # Null when there is no SQL to check.
    validation: ValidationResult | None = None


class ValidateRequest(BaseModel):
    sql: Annotated[str, StringConstraints(min_length=1, max_length=MAX_SQL_LENGTH)]
