"""Pydantic models that define the shape of API requests and responses."""

from typing import Annotated, Literal

from pydantic import BaseModel, StringConstraints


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
