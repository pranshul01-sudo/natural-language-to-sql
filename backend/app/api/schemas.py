"""Pydantic models that define the shape of API requests and responses."""

from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: Literal["ok"]
    app_name: str
    version: str
    environment: str


class ErrorResponse(BaseModel):
    detail: str
    code: str
