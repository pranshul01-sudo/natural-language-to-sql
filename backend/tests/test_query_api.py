"""The generate endpoint: input checks, error codes, and a run against PostgreSQL."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.database.connection import Database
from app.errors import LLMConfigurationError, LLMRefusedError, LLMResponseError
from app.llm.factory import create_provider
from app.llm.sql_generator import SqlGenerator
from app.main import create_app
from tests.conftest import FakeProvider

URL = "/api/query/generate"


@pytest.fixture
def make_client(offline_settings, company_schema):
    """A client that uses the saved schema, so the database can stay offline."""

    def build(provider) -> TestClient:
        app = create_app(offline_settings, llm_provider=provider)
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

    database = Database(online_settings)
    with database.connect() as connection:
        connection.execute(text(body["sql"]))
    database.close()
