"""The query endpoints: input checks, error codes, and a run against PostgreSQL."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.database.connection import Database
from app.errors import LLMConfigurationError, LLMRefusedError, LLMResponseError
from app.llm.factory import create_provider
from app.llm.provider import SqlDraft
from app.main import create_app
from tests.conftest import FakeProvider

URL = "/api/query/generate"


@pytest.fixture
def make_client(offline_settings, make_service, history):
    """The real app around a fake LLM and database, with its history in memory."""

    def build(provider) -> TestClient:
        app = create_app(offline_settings, llm_provider=provider)
        app.state.query_service = make_service(provider)
        app.state.query_history = history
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
    provider = FakeProvider("DROP TABLE products")

    body = make_client(provider).post(URL, json={"question": "Drop products"}).json()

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


@pytest.mark.parametrize("path", ["generate", "validate", "execute"])
def test_broken_unicode_is_a_clean_error(make_client, fake_provider, path):
    """Half of an emoji is legal in JSON but cannot be written back out as UTF-8."""
    body = b'{"question": "orders \\ud800", "sql": "SELECT \\ud800"}'

    response = make_client(fake_provider).post(
        f"/api/query/{path}", content=body, headers={"Content-Type": "application/json"}
    )

    assert response.status_code == 422
    assert "input" not in response.json()["detail"][0]


@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (LLMRefusedError(), 422, "llm_refused"),
        (LLMResponseError(), 502, "llm_invalid_response"),
        (LLMConfigurationError(), 503, "llm_not_configured"),
    ],
)
def test_llm_errors_have_stable_codes(make_client, error, status, code):
    client = make_client(FakeProvider(error))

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


def test_history_follows_a_question_from_draft_to_result(make_client):
    client = make_client(FakeProvider("SELECT price FROM products"))
    generated = client.post(URL, json={"question": "All product prices?"}).json()
    entry_url = f"/api/query/history/{generated['history_id']}"
    assert client.get(entry_url).json()["status"] == "not_run"

    run = {"sql": generated["validation"]["safe_sql"], "history_id": generated["history_id"]}
    executed = client.post("/api/query/execute", json=run).json()

    assert executed["history_id"] == generated["history_id"]
    entry = client.get(entry_url).json()
    assert entry["question"] == "All product prices?"
    assert entry["generated_sql"] == "SELECT price FROM products"
    assert entry["submitted_sql"] == run["sql"]
    assert (entry["status"], entry["row_count"], entry["execution_ms"]) == ("succeeded", 2, 1.5)
    assert entry["created_at"].endswith("Z")

    again = client.post(f"{entry_url}/run").json()

    assert again["rows"] == executed["rows"]
    page = client.get("/api/query/history", params={"limit": 1}).json()
    assert [e["id"] for e in page["entries"]] == [again["history_id"]]
    assert page["entries"][0]["question"] == "All product prices?"
    older = client.get("/api/query/history", params={"before_id": page["next_before_id"]}).json()
    assert [e["id"] for e in older["entries"]] == [generated["history_id"]]
    assert older["next_before_id"] is None


@pytest.mark.parametrize(
    ("method", "path", "status", "code"),
    [
        ("GET", "/api/query/history/12345", 404, "history_not_found"),
        ("POST", "/api/query/history/12345/run", 404, "history_not_found"),
        ("GET", "/api/query/history/0", 422, None),
        ("GET", "/api/query/history/99999999999", 422, None),
        ("GET", "/api/query/history/abc", 422, None),
        ("GET", "/api/query/history?limit=0", 422, None),
        ("GET", "/api/query/history?limit=101", 422, None),
        ("GET", "/api/query/history?before_id=-1", 422, None),
    ],
)
def test_bad_history_requests(make_client, fake_provider, method, path, status, code):
    response = make_client(fake_provider).request(method, path)

    assert response.status_code == status
    assert response.json().get("code") == code


def test_history_outage_is_reported_only_when_history_is_requested(
    offline_settings, make_service, fake_provider
):
    app = create_app(offline_settings, llm_provider=fake_provider)
    app.state.query_service = make_service(fake_provider, history=app.state.query_history)
    client = TestClient(app)

    executed = client.post("/api/query/execute", json={"sql": "SELECT price FROM products"})
    listed = client.get("/api/query/history")

    assert (executed.status_code, executed.json()["history_id"]) == (200, None)
    assert (listed.status_code, listed.json()["code"]) == (503, "history_unavailable")
    assert "hunter3" not in listed.text


@pytest.mark.integration
def test_history_works_with_postgresql(online_client):
    question = {"question": "Show orders for each customer"}
    generated = online_client.post(URL, json=question).json()
    run = {"sql": generated["validation"]["safe_sql"], "history_id": generated["history_id"]}

    executed = online_client.post("/api/query/execute", json=run).json()
    again = online_client.post(f"/api/query/history/{executed['history_id']}/run").json()

    entries = online_client.get("/api/query/history", params={"limit": 2}).json()["entries"]
    assert [e["id"] for e in entries] == [again["history_id"], generated["history_id"]]
    assert {e["status"] for e in entries} == {"succeeded"}
    assert {e["question"] for e in entries} == {question["question"]}


@pytest.mark.integration
def test_postgresql_finds_mistakes_before_the_query_runs(online_client):
    """The validator checks names, not types, so only PostgreSQL can catch this one."""
    sql = "SELECT id FROM it_shop.customers WHERE email > 5"

    body = online_client.post("/api/query/validate", json={"sql": sql}).json()

    assert body["is_valid"] is False
    assert body["safe_sql"] is None
    assert body["issues"][0]["code"] == "rejected_by_database"
    assert "operator does not exist" in body["issues"][0]["message"]
