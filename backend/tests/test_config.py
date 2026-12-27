"""Settings tests. _env_file=None keeps them independent of the local .env."""

import pytest
from pydantic import ValidationError

from app.config import Settings


def test_defaults_without_env_file(monkeypatch):
    monkeypatch.delenv("APP_NAME", raising=False)
    monkeypatch.delenv("APP_ENV", raising=False)

    settings = Settings(_env_file=None)

    assert settings.app_name == "Natural Language to SQL"
    assert settings.app_env == "development"


def test_environment_variable_overrides_env_file(monkeypatch, tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("APP_NAME=From file\nAPP_ENV=test\n", encoding="utf-8")
    monkeypatch.delenv("APP_NAME", raising=False)
    monkeypatch.setenv("APP_ENV", "production")

    settings = Settings(_env_file=env_file)

    assert settings.app_name == "From file"
    assert settings.app_env == "production"


def test_invalid_environment_is_rejected(monkeypatch):
    monkeypatch.setenv("APP_ENV", "banana")

    with pytest.raises(ValidationError):
        Settings(_env_file=None)
