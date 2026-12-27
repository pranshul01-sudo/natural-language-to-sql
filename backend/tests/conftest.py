"""Shared fixtures.

Integration tests use company_test_db only. They create two schemas as the test
role, then run the application against them as the read-only role.
"""

import socket
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL, StaticPool, create_engine, text

from app.config import PROJECT_ROOT, Settings
from app.database.models import DatabaseSchema
from app.database.schema_cache import SchemaCache
from app.errors import QueryRejectedError
from app.llm.provider import LLMReply, SqlDraft, SqlPrompt
from app.llm.sql_generator import SqlGenerator
from app.main import create_app
from app.repositories.query_history import QueryHistory
from app.services.query_executor import QueryResult, ResultColumn
from app.services.query_service import QueryService
from app.services.sql_validator import SqlValidator

TEST_DATABASE = "company_test_db"

CREATE_TEST_SCHEMAS = """
DROP SCHEMA IF EXISTS it_shop, it_private CASCADE;
CREATE SCHEMA it_shop;
CREATE SCHEMA it_private;

CREATE TYPE it_shop.order_state AS ENUM ('open', 'closed');

CREATE TABLE it_shop.customers (
    id integer PRIMARY KEY,
    email varchar(255) NOT NULL UNIQUE,
    nickname text
);
CREATE TABLE it_shop.orders (
    id integer PRIMARY KEY,
    customer_id integer NOT NULL REFERENCES it_shop.customers,
    state it_shop.order_state NOT NULL,
    total numeric(10, 2) NOT NULL
);
COMMENT ON COLUMN it_shop.orders.total IS 'Total in USD';
CREATE TABLE it_shop.order_lines (
    order_id integer REFERENCES it_shop.orders,
    line_number integer,
    PRIMARY KEY (order_id, line_number)
);

-- The reader gets no access to api_keys, so it must be invisible.
CREATE TABLE it_shop.api_keys (id integer PRIMARY KEY);
CREATE TABLE it_shop.shipments (
    id integer PRIMARY KEY,
    order_id integer,
    line_number integer,
    api_key_id integer REFERENCES it_shop.api_keys,
    FOREIGN KEY (order_id, line_number) REFERENCES it_shop.order_lines
);

-- Readable by the role, but in a schema the app is not configured to expose.
CREATE TABLE it_private.salaries (id integer PRIMARY KEY);

GRANT USAGE ON SCHEMA it_shop, it_private TO nl2sql_reader;
GRANT SELECT ON it_shop.customers, it_shop.orders, it_shop.order_lines,
    it_shop.shipments, it_private.salaries TO nl2sql_reader;
"""


class IntegrationSettings(BaseSettings):
    """The parts of .env that the integration tests need."""

    model_config = SettingsConfigDict(env_file=PROJECT_ROOT / ".env", extra="ignore")

    target_db_host: str = "127.0.0.1"
    target_db_port: int = 5434
    target_db_password: SecretStr
    test_db_password: SecretStr


@pytest.fixture(scope="session")
def test_owner_engine():
    """Connects as the role that owns the test database."""
    env = IntegrationSettings()
    engine = create_engine(
        URL.create(
            "postgresql+psycopg",
            username="nl2sql_test",
            password=env.test_db_password.get_secret_value(),
            host=env.target_db_host,
            port=env.target_db_port,
            database=TEST_DATABASE,
        ),
        connect_args={"connect_timeout": 5},
    )
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def test_schemas(test_owner_engine):
    with test_owner_engine.begin() as connection:
        connection.execute(text(CREATE_TEST_SCHEMAS))
        connection.execute(text("DROP TABLE IF EXISTS query_history"))
    yield
    with test_owner_engine.begin() as connection:
        connection.execute(text("DROP SCHEMA it_shop, it_private CASCADE"))
        connection.execute(text("DROP TABLE IF EXISTS query_history"))


@pytest.fixture
def online_settings(test_schemas) -> Settings:
    """Application settings that point at the test database as the read-only role."""
    env = IntegrationSettings()
    return Settings(
        _env_file=None,
        app_name="Test App",
        app_env="test",
        allowed_hosts=["testserver"],
        target_db_host=env.target_db_host,
        target_db_port=env.target_db_port,
        target_db_name=TEST_DATABASE,
        target_db_user="nl2sql_reader",
        target_db_password=env.target_db_password,
        target_db_schemas=["it_shop"],
        # Tests keep their history in the test database, never in the real one.
        app_db_host=env.target_db_host,
        app_db_port=env.target_db_port,
        app_db_name=TEST_DATABASE,
        app_db_user="nl2sql_test",
        app_db_password=env.test_db_password,
    )


@pytest.fixture
def offline_settings() -> Settings:
    """Settings that point at a port where nothing is listening."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        unused_port = probe.getsockname()[1]
    return Settings(
        _env_file=None,
        app_name="Test App",
        app_env="test",
        allowed_hosts=["testserver"],
        target_db_host="127.0.0.1",
        target_db_port=unused_port,
        target_db_name="missing_db",
        target_db_user="someone",
        target_db_password="hunter2-secret",
        db_connect_timeout_seconds=2,
        app_db_host="127.0.0.1",
        app_db_port=unused_port,
        app_db_password="hunter3-secret",
    )


@pytest.fixture
def online_client(online_settings):
    with TestClient(create_app(online_settings)) as client:
        yield client


@pytest.fixture
def offline_client(offline_settings):
    with TestClient(create_app(offline_settings)) as client:
        yield client


@pytest.fixture(scope="session")
def company_schema() -> DatabaseSchema:
    """The sample database's schema, saved to a file so unit tests need no database."""
    path = Path(__file__).parent / "fixtures" / "company_schema.json"
    return DatabaseSchema.model_validate_json(path.read_text(encoding="utf-8"))


class FakeProvider:
    """Gives prepared replies in order and records the prompts. The last one repeats.

    A reply is a draft, SQL text, or an error to raise.
    """

    name = "fake"

    def __init__(self, *replies: SqlDraft | str | Exception):
        self.replies = list(replies) or ["SELECT 1"]
        self.prompts: list[SqlPrompt] = []

    def generate_sql(self, prompt: SqlPrompt) -> LLMReply:
        reply = self.replies[min(len(self.prompts), len(self.replies) - 1)]
        self.prompts.append(prompt)
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, str):
            reply = SqlDraft(outcome="sql", sql=reply, message=None)
        return LLMReply(draft=reply, model="fake-1", input_tokens=100, output_tokens=20)


class FakeExecutor:
    """Stands in for the database. Set an error to make planning or running fail."""

    def __init__(self) -> None:
        self.plan_error: Exception | None = None
        self.run_error: Exception | None = None
        self.ran: list[str] = []

    def plan(self, query) -> None:
        if self.plan_error:
            raise self.plan_error

    def run(self, query) -> QueryResult:
        if not query.is_valid:
            raise QueryRejectedError("Refused.")
        self.ran.append(query.safe_sql)
        if self.run_error:
            raise self.run_error
        return QueryResult(
            columns=[ResultColumn(name="price", kind="number")],
            rows=[[1], [2]],
            row_count=2,
            may_have_more_rows=False,
            execution_ms=1.5,
        )


@pytest.fixture
def fake_provider() -> FakeProvider:
    return FakeProvider()


@pytest.fixture
def fake_executor() -> FakeExecutor:
    return FakeExecutor()


@pytest.fixture
def history() -> QueryHistory:
    """A history in memory, so unit tests need no database server."""
    engine = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    store = QueryHistory(engine)
    yield store
    store.close()


@pytest.fixture
def make_service(company_schema, fake_executor, history):
    """The real service, generator and validator around a fake LLM and database."""

    def build(provider, max_corrections=2, history=history) -> QueryService:
        return QueryService(
            schema_cache=SchemaCache(lambda: company_schema, ttl_seconds=300),
            generator=SqlGenerator(lambda: company_schema, provider, max_tables=10),
            validator=SqlValidator(max_rows=500),
            executor=fake_executor,
            history=history,
            max_corrections=max_corrections,
        )

    return build
