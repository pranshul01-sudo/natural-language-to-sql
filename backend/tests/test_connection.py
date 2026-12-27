"""Connection handling: safe failures, and proof that the app's role is read-only."""

import logging
import time

import pytest
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.database.connection import Database
from app.errors import DatabaseUnavailableError


def test_unreachable_database_raises_safe_error(offline_settings, caplog):
    with caplog.at_level(logging.DEBUG), pytest.raises(DatabaseUnavailableError) as error:
        Database(offline_settings).check()

    assert "hunter2-secret" not in str(error.value)
    assert "Database connection failed" in caplog.text
    assert "hunter2-secret" not in caplog.text


def test_password_with_special_characters_is_preserved(offline_settings):
    password = "p@ss:w/rd#1?%"
    settings = offline_settings.model_copy(update={"target_db_password": SecretStr(password)})

    url = Database(settings)._engine.url

    assert url.password == password
    assert url.host == "127.0.0.1"
    assert password not in str(url)


@pytest.mark.integration
def test_wrong_password_raises_safe_error(online_settings, caplog):
    settings = online_settings.model_copy(
        update={"target_db_password": SecretStr("wrong-password-123")}
    )

    with caplog.at_level(logging.DEBUG), pytest.raises(DatabaseUnavailableError):
        Database(settings).check()

    assert "wrong-password-123" not in caplog.text


@pytest.mark.integration
@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO it_shop.customers VALUES (1, 'a@b.example')",
        "UPDATE it_shop.customers SET nickname = 'x'",
        "DELETE FROM it_shop.customers",
        "DROP TABLE it_shop.customers",
        "CREATE TABLE it_shop.sneaky (id integer)",
        "CREATE TEMP TABLE sneaky (id integer)",
    ],
)
@pytest.mark.parametrize(
    ("transaction_mode", "sqlstate"),
    [
        ("READ ONLY", "25006"),  # read_only_sql_transaction
        # A session can switch read-only mode off, so missing privileges must be
        # enough on their own.
        ("READ WRITE", "42501"),  # insufficient_privilege
    ],
)
def test_reader_role_cannot_write(online_settings, statement, transaction_mode, sqlstate):
    database = Database(online_settings)
    with database.connect() as connection:
        connection.execute(text(f"SET TRANSACTION {transaction_mode}"))
        with pytest.raises(DBAPIError) as error:
            connection.execute(text(statement))
    database.close()

    assert error.value.orig.sqlstate == sqlstate


@pytest.mark.integration
def test_reader_sessions_are_read_only_by_default(online_settings):
    database = Database(online_settings)
    with database.connect() as connection:
        assert connection.execute(text("SHOW transaction_read_only")).scalar_one() == "on"
    database.close()


@pytest.mark.integration
def test_slow_queries_are_cancelled(online_settings):
    database = Database(online_settings.model_copy(update={"query_timeout_seconds": 1}))
    started = time.perf_counter()

    with database.connect() as connection, pytest.raises(DBAPIError) as error:
        connection.execute(text("SELECT pg_sleep(20)"))
    database.close()

    assert error.value.orig.sqlstate == "57014"  # query_canceled
    assert time.perf_counter() - started < 5


@pytest.mark.integration
def test_disk_limit_cannot_be_raised_by_the_session(online_settings):
    database = Database(online_settings)
    with database.connect() as connection:
        assert connection.execute(text("SHOW temp_file_limit")).scalar_one() == "256MB"
        with pytest.raises(DBAPIError) as error:
            connection.execute(text("SET temp_file_limit = -1"))
    database.close()

    assert error.value.orig.sqlstate == "42501"  # insufficient_privilege
