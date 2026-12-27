"""Application settings, loaded from environment variables and the root .env file."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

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


@lru_cache
def get_settings() -> Settings:
    """Return one shared Settings instance so .env is read only once."""
    return Settings()
