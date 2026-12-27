"""Cache rules, tested with a fake clock so nothing has to sleep."""

from datetime import UTC, datetime

import pytest

from app.database.models import DatabaseSchema
from app.database.schema_cache import SchemaCache


class FakeSource:
    """Returns a new schema on every load and controls the time."""

    def __init__(self):
        self.loads = 0
        self.now = 0.0
        self.error = None

    def load(self) -> DatabaseSchema:
        if self.error:
            raise self.error
        self.loads += 1
        return DatabaseSchema(
            database=f"load-{self.loads}",
            tables=[],
            inspected_at=datetime.now(UTC),
            inspection_ms=0,
        )


@pytest.fixture
def source():
    return FakeSource()


@pytest.fixture
def cache(source):
    return SchemaCache(source.load, ttl_seconds=60, clock=lambda: source.now)


def test_second_read_uses_the_cache(cache, source):
    assert cache.get() is cache.get()
    assert source.loads == 1


def test_expired_schema_is_reloaded(cache, source):
    cache.get()
    source.now = 59.9
    assert cache.get().database == "load-1"
    source.now = 60
    assert cache.get().database == "load-2"


def test_refresh_forces_a_reload(cache):
    cache.get()
    assert cache.get(refresh=True).database == "load-2"


def test_failed_load_is_not_cached(cache, source):
    source.error = RuntimeError("database down")
    with pytest.raises(RuntimeError):
        cache.get()

    source.error = None
    assert cache.get().database == "load-1"
