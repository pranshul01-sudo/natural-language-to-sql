"""Keeps the inspected schema in memory so each question does not re-read it."""

import time
from collections.abc import Callable
from threading import Lock

from app.database.models import DatabaseSchema


class SchemaCache:
    """Reloads when asked to, or when the cached copy is older than the TTL."""

    def __init__(
        self,
        load: Callable[[], DatabaseSchema],
        ttl_seconds: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._load = load
        self._ttl_seconds = ttl_seconds
        self._clock = clock
        self._lock = Lock()
        self._schema: DatabaseSchema | None = None
        self._expires_at = 0.0

    def get(self, refresh: bool = False) -> DatabaseSchema:
        # FastAPI runs these routes in threads. The lock stops several requests
        # from inspecting the database at once when the cache is empty.
        with self._lock:
            if refresh or self._schema is None or self._clock() >= self._expires_at:
                self._schema = self._load()
                self._expires_at = self._clock() + self._ttl_seconds
            return self._schema
