"""Settings tests. _env_file=None keeps them independent of the local .env."""

import pytest
import yaml
from pydantic import ValidationError

from app.config import PROJECT_ROOT, Settings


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


@pytest.mark.parametrize("schema", ["pg_catalog", "PG_TOAST", "information_schema"])
def test_system_schemas_are_rejected(schema):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, target_db_schemas=["public", schema])


def test_schemas_are_read_from_json(monkeypatch):
    monkeypatch.setenv("TARGET_DB_SCHEMAS", '["sales", "hr"]')

    assert Settings(_env_file=None).target_db_schemas == ["sales", "hr"]


def test_password_is_masked_when_printed():
    settings = Settings(_env_file=None, target_db_password="hunter2-secret")

    assert "hunter2-secret" not in repr(settings)


def test_docker_passes_every_setting_and_nothing_else():
    """A forgotten setting would be ignored in Docker. An extra one could be a secret."""
    compose = yaml.safe_load((PROJECT_ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    passed = set(compose["services"]["backend"]["environment"])

    assert passed == {name.upper() for name in Settings.model_fields}
