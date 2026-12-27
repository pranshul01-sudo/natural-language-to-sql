"""Connection management for the target database."""

import logging

from sqlalchemy import URL, Connection, create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError

from app.config import Settings
from app.database.models import DatabaseStatus
from app.errors import DatabaseUnavailableError

logger = logging.getLogger(__name__)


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
            },
        )

    def connect(self) -> Connection:
        """Borrow a connection. Use it in a with block so it returns to the pool."""
        try:
            return self._engine.connect()
        except (OperationalError, PoolTimeoutError) as exc:
            # The driver's message names the host and user but never the password.
            logger.warning("Database connection failed: %s", getattr(exc, "orig", exc))
            raise DatabaseUnavailableError() from exc

    def check(self) -> DatabaseStatus:
        """Prove the database answers a query. Raises DatabaseUnavailableError if not."""
        with self.connect() as connection:
            version = connection.execute(text("SHOW server_version")).scalar_one()
        return DatabaseStatus(connected=True, database=self.name, server_version=version)

    def close(self) -> None:
        """Drop pooled connections. The next connect() opens a fresh one."""
        self._engine.dispose()
