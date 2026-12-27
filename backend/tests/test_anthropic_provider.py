"""The real SDK against a fake network, so requests and replies are checked for free."""

import json
import logging

import anthropic
import httpx2
import pytest

from app.errors import (
    LLMConfigurationError,
    LLMRateLimitError,
    LLMRefusedError,
    LLMResponseError,
    LLMUnavailableError,
)
from app.llm.anthropic_provider import AnthropicProvider
from app.llm.prompt_builder import build_prompt

API_KEY = "sk-test-not-a-real-key"
GOOD_DRAFT = {"outcome": "sql", "sql": "SELECT count(*) FROM public.products", "message": None}


def reply(content, stop_reason="end_turn", status=200):
    return httpx2.Response(
        status,
        headers={"request-id": "req_test"},
        json={
            "id": "msg_test",
            "type": "message",
            "role": "assistant",
            "model": "claude-opus-5-6",
            "content": content,
            "stop_reason": stop_reason,
            "stop_sequence": None,
            "usage": {"input_tokens": 321, "output_tokens": 45},
        },
    )


def text(value) -> dict:
    return {"type": "text", "text": value if isinstance(value, str) else json.dumps(value)}


@pytest.fixture
def prompt(company_schema):
    tables = [t for t in company_schema.tables if t.name == "products"]
    return build_prompt("How many products are there?", tables)


@pytest.fixture
def ask(prompt):
    """Send the prompt through a provider whose network always gives the same answer."""

    def run(answer, model="claude-opus-5-6"):
        requests = []

        def handler(request: httpx2.Request) -> httpx2.Response:
            requests.append(request)
            if isinstance(answer, Exception):
                raise answer
            return answer

        run.requests = requests
        client = anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler))
        provider = AnthropicProvider(model, API_KEY, timeout_seconds=5, http_client=client)
        return provider.generate_sql(prompt)

    return run


def test_successful_reply(ask):
    # A thinking block comes first, as it does with real replies.
    thinking = {"type": "thinking", "thinking": "", "signature": "x"}

    result = ask(reply([thinking, text(GOOD_DRAFT)]))

    assert result.draft.sql == "SELECT count(*) FROM public.products"
    assert result.model == "claude-opus-5-6"
    assert (result.input_tokens, result.output_tokens) == (321, 45)


def test_request_contents(ask, prompt):
    ask(reply([text(GOOD_DRAFT)]))

    (request,) = ask.requests
    body = json.loads(request.content)
    assert body["model"] == "claude-opus-5-6"
    assert body["system"] == prompt.system
    assert body["messages"] == [{"role": "user", "content": prompt.user}]
    assert body["output_config"]["effort"] == "medium"
    schema = body["output_config"]["format"]["schema"]
    assert schema["required"] == ["outcome", "sql", "message"]
    assert schema["additionalProperties"] is False
    # The key belongs in a header only.
    assert API_KEY not in request.content.decode()


@pytest.mark.parametrize(
    ("model", "has_fallback"),
    [("claude-opus-5-6", True), ("claude-sonnet-5-6", True), ("claude-haiku-5-5", False)],
)
def test_fallback_is_sent_only_to_models_that_support_it(ask, model, has_fallback):
    ask(reply([text(GOOD_DRAFT)]), model=model)

    (request,) = ask.requests
    assert ("fallbacks" in json.loads(request.content)) is has_fallback
    beta = request.headers.get("anthropic-beta", "")
    assert ("server-side-fallback-2026-07-01" in beta) is has_fallback


@pytest.mark.parametrize(
    ("answer", "error"),
    [
        (reply([], stop_reason="refusal"), LLMRefusedError),
        # Partial text before a refusal must not be parsed or reported as bad JSON.
        (reply([text('{"outcome": "sq')], stop_reason="refusal"), LLMRefusedError),
        # A complete-looking draft still counts as cut off if the model did not finish.
        (reply([text(GOOD_DRAFT)], stop_reason="max_tokens"), LLMResponseError),
        (reply([text(GOOD_DRAFT)], stop_reason="schema_enforcement_failed"), LLMResponseError),
        (reply([]), LLMResponseError),
        (reply([text("Sure! SELECT 1")]), LLMResponseError),
        (reply([text({"outcome": "sql", "sql": None, "message": None})]), LLMResponseError),
    ],
)
def test_unusable_replies_raise(ask, answer, error):
    with pytest.raises(error):
        ask(answer)


@pytest.mark.parametrize(
    ("status", "error_type", "error"),
    [
        (400, "invalid_request_error", LLMResponseError),
        (401, "authentication_error", LLMConfigurationError),
        (402, "billing_error", LLMUnavailableError),
        (403, "permission_error", LLMConfigurationError),
        (404, "not_found_error", LLMConfigurationError),
        (429, "rate_limit_error", LLMRateLimitError),
        (500, "api_error", LLMUnavailableError),
        (529, "overloaded_error", LLMUnavailableError),
    ],
)
def test_api_errors_are_translated(ask, caplog, status, error_type, error):
    answer = httpx2.Response(
        status,
        # Tells the SDK not to retry, which keeps this test fast.
        headers={"x-should-retry": "false", "request-id": "req_test"},
        json={"type": "error", "error": {"type": error_type, "message": "provider detail"}},
    )

    with caplog.at_level(logging.DEBUG), pytest.raises(error) as raised:
        ask(answer)

    # Details go to the log for the developer, not to the user, and never the key.
    assert "provider detail" not in raised.value.message
    assert "provider detail" in caplog.text
    assert "req_test" in caplog.text
    assert API_KEY not in caplog.text


@pytest.mark.parametrize(
    "failure", [httpx2.ConnectError("no route"), httpx2.ReadTimeout("too slow")]
)
def test_network_failures_are_retried_once_then_reported(ask, failure):
    with pytest.raises(LLMUnavailableError):
        ask(failure)

    assert len(ask.requests) == 2


def test_missing_credentials_are_explained(monkeypatch, tmp_path, prompt):
    for name in (
        "ANTHROPIC_API_KEY",
        "ANTHROPIC_AUTH_TOKEN",
        "ANTHROPIC_PROFILE",
        "ANTHROPIC_CONFIG_DIR",
    ):
        monkeypatch.delenv(name, raising=False)
    # Hide any sign-in saved on the developer's machine.
    for name in ("HOME", "USERPROFILE", "APPDATA", "XDG_CONFIG_HOME"):
        monkeypatch.setenv(name, str(tmp_path))

    provider = AnthropicProvider("claude-opus-5-6", api_key=None, timeout_seconds=5)

    with pytest.raises(LLMConfigurationError, match="ANTHROPIC_API_KEY"):
        provider.generate_sql(prompt)
