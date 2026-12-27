"""Application settings, loaded from environment variables and the root .env file."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/app/config.py -> parents[2] is the repository root. Using an absolute
# path means the .env file is found no matter which folder uvicorn starts from.
PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Typed settings. Real environment variables take priority over .env values."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Natural Language to SQL"
    app_env: Literal["development", "test", "production"] = "development"

    # The host names this server answers to. Any other name in a request is refused.
    allowed_hosts: list[str] = Field(default=["localhost", "127.0.0.1"], min_length=1)

    # Target database: the one users ask questions about.
    target_db_host: str = "127.0.0.1"
    target_db_port: int = 5434
    target_db_name: str = "company_db"
    target_db_user: str = "nl2sql_reader"
    # SecretStr prints as ********** so it cannot leak through logs or repr().
    target_db_password: SecretStr = SecretStr("")
    target_db_schemas: list[str] = Field(default=["public"], min_length=1)

    db_connect_timeout_seconds: int = Field(default=5, ge=2, le=60)
    schema_cache_ttl_seconds: int = Field(default=300, ge=0)

    # Limits on every generated query.
    query_timeout_seconds: int = Field(default=10, ge=1, le=300)
    max_result_rows: int = Field(default=500, ge=1, le=10_000)
    max_result_bytes: int = Field(default=5_000_000, ge=1_000, le=100_000_000)

    # Application database: this app's own data. Never the same as the target database.
    app_db_host: str = "127.0.0.1"
    app_db_port: int = 5434
    app_db_name: str = "nl2sql_app"
    app_db_user: str = "nl2sql_app"
    app_db_password: SecretStr = SecretStr("")

    # How often the LLM may try again when its SQL is wrong. Each try costs one LLM call.
    max_sql_corrections: int = Field(default=2, ge=0, le=3)

    # The mock provider is the default, so nothing costs money until you opt in.
    llm_provider: Literal["mock", "anthropic"] = "mock"
    llm_timeout_seconds: float = Field(default=60, gt=0, le=600)
    anthropic_api_key: SecretStr = SecretStr("")
    anthropic_model: str = "claude-opus-5-6"
    # The most tables one question may match. Tables needed for joins can be added on top.
    schema_context_max_tables: int = Field(default=10, ge=1)

    @field_validator("target_db_schemas")
    @classmethod
    def reject_system_schemas(cls, schemas: list[str]) -> list[str]:
        for name in schemas:
            if name.lower().startswith("pg_") or name.lower() == "information_schema":
                raise ValueError(f"System schema '{name}' cannot be exposed")
        return schemas


@lru_cache
def get_settings() -> Settings:
    """Return one shared Settings instance so .env is read only once."""
    return Settings()
