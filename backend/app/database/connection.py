"""Connection management for the target database."""

import logging

from psycopg.types.string import TextLoader
from sqlalchemy import URL, Connection, create_engine, event, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError

from app.config import Settings
from app.database.models import DatabaseStatus
from app.errors import DatabaseBusyError, DatabaseUnavailableError

logger = logging.getLogger(__name__)

# Types to keep as PostgreSQL writes them. Python's own types would lose information: an
# interval of "1 year 2 mons" becomes 426 days, and the date "infinity" raises an error.
_KEEP_AS_TEXT = ("date", "time", "timetz", "timestamp", "timestamptz", "interval", "bytea")


def _session_options(settings: Settings) -> str:
    """Settings PostgreSQL applies to every session, before any query runs.

    Read-only mode is also set on the sample role. Repeating it here protects databases
    whose role was not set up as carefully.
    """
    return (
        "-c default_transaction_read_only=on"
        # The validator writes text the standard way. The old non-standard mode reads
        # backslashes differently, which could move the end of a string.
        " -c standard_conforming_strings=on"
        f" -c statement_timeout={settings.query_timeout_seconds * 1000}"
        " -c lock_timeout=2000"
    )


def _keep_types_as_text(driver_connection, _record) -> None:
    for name in _KEEP_AS_TEXT:
        driver_connection.adapters.register_loader(name, TextLoader)


class Database:
    """Owns the connection pool. Creating it does not connect; that happens on use."""

    def __init__(self, settings: Settings) -> None:
        self.name = settings.target_db_name
        # URL.create escapes special characters, so any password works.
        url = URL.create(
            "postgresql+psycopg",
            username=settings.target_db_user,
            password=settings.target_db_password.get_secret_value(),
            host=settings.target_db_host,
            port=settings.target_db_port,
            database=settings.target_db_name,
        )
        self._engine = create_engine(
            url,
            pool_size=5,
            max_overflow=0,
            pool_timeout=settings.db_connect_timeout_seconds,
            # Test pooled connections before use, so a database restart is harmless.
            pool_pre_ping=True,
            hide_parameters=True,
            connect_args={
                "connect_timeout": settings.db_connect_timeout_seconds,
                "application_name": "nl2sql",
                "options": _session_options(settings),
            },
        )

        event.listen(self._engine, "connect", _keep_types_as_text)

    def connect(self) -> Connection:
        """Borrow a connection. Use it in a with block so it returns to the pool."""
        try:
            return self._engine.connect()
        except PoolTimeoutError as exc:
            logger.warning("All database connections are in use")
            raise DatabaseBusyError() from exc
        except OperationalError as exc:
            # The driver's message names the host and user but never the password.
            logger.warning("Database connection failed: %s", exc.orig)
            raise DatabaseUnavailableError() from exc

    def check(self) -> DatabaseStatus:
        """Prove the database answers a query. Raises DatabaseUnavailableError if not."""
        with self.connect() as connection:
            version = connection.execute(text("SHOW server_version")).scalar_one()
        return DatabaseStatus(connected=True, database=self.name, server_version=version)

    def close(self) -> None:
        """Drop pooled connections. The next connect() opens a fresh one."""
        self._engine.dispose()
