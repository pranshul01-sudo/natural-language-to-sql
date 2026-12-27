"""The query endpoints: input checks, error codes, and a run against PostgreSQL."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.database.connection import Database
from app.database.schema_cache import SchemaCache
from app.errors import LLMConfigurationError, LLMRefusedError, LLMResponseError
from app.llm.factory import create_provider
from app.llm.provider import SqlDraft
from app.llm.sql_generator import SqlGenerator
from app.main import create_app
from tests.conftest import FakeProvider

URL = "/api/query/generate"


@pytest.fixture
def make_client(offline_settings, company_schema):
    """A client that uses the saved schema, so the database can stay offline."""

    def build(provider) -> TestClient:
        app = create_app(offline_settings, llm_provider=provider)
        app.state.schema_cache = SchemaCache(lambda: company_schema, ttl_seconds=300)
        app.state.sql_generator = SqlGenerator(lambda: company_schema, provider, max_tables=10)
        return TestClient(app)

    return build


def test_generate_returns_the_draft(make_client, fake_provider):
    response = make_client(fake_provider).post(URL, json={"question": "  How many products? "})

    assert response.status_code == 200
    body = response.json()
    assert body["question"] == "How many products?"
    assert body["outcome"] == "sql"
    assert body["sql"] == "SELECT 1"
    assert body["tables"] == [
        {"schema_name": "public", "name": "products", "reason": "matched"}
    ]
    assert body["validation"]["is_valid"]


def test_unsafe_sql_from_the_llm_is_flagged(make_client):
    draft = SqlDraft(outcome="sql", sql="DROP TABLE products", message=None)

    body = make_client(FakeProvider(draft)).post(URL, json={"question": "Drop products"}).json()

    assert body["validation"]["is_valid"] is False
    assert body["validation"]["safe_sql"] is None
    assert body["validation"]["issues"][0]["code"] == "not_read_only"


def test_nothing_is_validated_when_there_is_no_sql(make_client):
    draft = SqlDraft(outcome="unsupported", sql=None, message="No such data.")

    body = make_client(FakeProvider(draft)).post(URL, json={"question": "Any products?"}).json()

    assert body["validation"] is None


def test_validate_endpoint(make_client, fake_provider):
    client = make_client(fake_provider)

    good = client.post("/api/query/validate", json={"sql": "SELECT price FROM products"})
    bad = client.post("/api/query/validate", json={"sql": "DELETE FROM products"})

    assert (good.status_code, good.json()["is_valid"]) == (200, True)
    # A rejection is a successful check, so it is not an HTTP error.
    assert (bad.status_code, bad.json()["is_valid"]) == (200, False)
    assert fake_provider.prompts == []


@pytest.mark.parametrize("body", [{}, {"sql": ""}, {"sql": "x" * 10_001}, {"sql": None}])
def test_validate_rejects_bad_requests(make_client, fake_provider, body):
    response = make_client(fake_provider).post("/api/query/validate", json=body)

    assert response.status_code == 422


@pytest.mark.parametrize(
    "body", [{}, {"question": ""}, {"question": "  a  "}, {"question": "x" * 501}, {"question": 5}]
)
def test_invalid_questions_never_reach_the_llm(make_client, fake_provider, body):
    response = make_client(fake_provider).post(URL, json=body)

    assert response.status_code == 422
    assert fake_provider.prompts == []


@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (LLMRefusedError(), 422, "llm_refused"),
        (LLMResponseError(), 502, "llm_invalid_response"),
        (LLMConfigurationError(), 503, "llm_not_configured"),
    ],
)
def test_llm_errors_have_stable_codes(make_client, error, status, code):
    client = make_client(FakeProvider(error=error))

    response = client.post(URL, json={"question": "How many products?"})

    assert response.status_code == status
    assert response.json() == {"detail": error.message, "code": code}


def test_offline_database_is_reported(offline_settings, fake_provider):
    client = TestClient(create_app(offline_settings, llm_provider=fake_provider))

    response = client.post(URL, json={"question": "How many products?"})

    assert response.status_code == 503
    assert response.json()["code"] == "database_unavailable"
    assert fake_provider.prompts == []


@pytest.mark.parametrize("name", ["mock", "anthropic"])
def test_setting_chooses_the_provider(offline_settings, name):
    settings = offline_settings.model_copy(update={"llm_provider": name})

    assert create_provider(settings).name == name


@pytest.mark.integration
def test_generated_sql_is_valid_postgresql(online_client, online_settings):
    response = online_client.post(URL, json={"question": "Show orders for each customer"})

    body = response.json()
    assert response.status_code == 200
    assert body["provider"] == "mock"
    assert {t["name"] for t in body["tables"]} == {"orders", "customers"}

    assert body["validation"]["is_valid"]

    database = Database(online_settings)
    with database.connect() as connection:
        connection.execute(text(body["validation"]["safe_sql"]))
    database.close()
