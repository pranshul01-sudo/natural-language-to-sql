"""Generates SQL with Claude through the official Anthropic SDK."""

import logging

import anthropic
from pydantic import ValidationError

from app.errors import (
    LLMConfigurationError,
    LLMRateLimitError,
    LLMRefusedError,
    LLMResponseError,
    LLMUnavailableError,
)
from app.llm.provider import LLMReply, SqlDraft, SqlPrompt

logger = logging.getLogger(__name__)

# Covers the model's reasoning as well as the short JSON answer.
MAX_TOKENS = 16_000
EFFORT = "medium"

# If a safety classifier declines a request, these models can have the API retry it on
# another model. Other models reject the option, so it is sent only to these.
FALLBACK_BETA = "server-side-fallback-2026-07-01"
MODELS_WITH_FALLBACK = (
    "claude-fable-5",
    "claude-opus-5",
    "claude-sonnet-5-5",
    "claude-sonnet-5-6",
)


class AnthropicProvider:
    name = "anthropic"

    def __init__(
        self,
        model: str,
        api_key: str | None,
        timeout_seconds: float,
        http_client: anthropic.DefaultHttpxClient | None = None,
    ) -> None:
        self._model = model
        self._client = anthropic.Anthropic(
            api_key=api_key,
            timeout=timeout_seconds,
            # The SDK waits and retries on rate limits, overloads and network errors.
            max_retries=1,
            http_client=http_client,
        )
        self._schema = anthropic.transform_schema(SqlDraft)

    def generate_sql(self, prompt: SqlPrompt) -> LLMReply:
        response = self._send(prompt)

        # Check why the model stopped before reading anything it wrote. A refusal or a
        # cut-off reply also arrives as HTTP 200, and must never be treated as SQL.
        if response.stop_reason == "refusal":
            raise LLMRefusedError()
        text = next((b.text for b in reversed(response.content) if b.type == "text"), None)
        if response.stop_reason != "end_turn" or text is None:
            logger.error(
                "Unusable reply: stop_reason=%s request_id=%s",
                response.stop_reason,
                response._request_id,
            )
            raise LLMResponseError()

        try:
            draft = SqlDraft.model_validate_json(text)
        except ValidationError as exc:
            logger.error("Reply did not match the schema: request_id=%s", response._request_id)
            raise LLMResponseError() from exc

        return LLMReply(
            draft=draft,
            model=response.model,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
        )

    def _send(self, prompt: SqlPrompt):
        # Without credentials the SDK raises a bare TypeError, so check first. It may have
        # found some in the environment even if .env has none.
        if not (self._client.api_key or self._client.auth_token or self._client.credentials):
            raise LLMConfigurationError()

        options = {}
        if self._model.startswith(MODELS_WITH_FALLBACK):
            options = {"betas": [FALLBACK_BETA], "fallbacks": "default"}
        try:
            return self._client.beta.messages.create(
                model=self._model,
                max_tokens=MAX_TOKENS,
                system=prompt.system,
                messages=[{"role": "user", "content": prompt.user}],
                # Structured output: the API constrains the reply to this JSON schema.
                output_config={
                    "effort": EFFORT,
                    "format": {"type": "json_schema", "schema": self._schema},
                },
                **options,
            )
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as exc:
            _log(exc)
            raise LLMConfigurationError(
                "The LLM provider rejected the credentials. Check ANTHROPIC_API_KEY."
            ) from exc
        except anthropic.NotFoundError as exc:
            _log(exc)
            raise LLMConfigurationError(
                f"The model '{self._model}' is not available. Check ANTHROPIC_MODEL."
            ) from exc
        except anthropic.RateLimitError as exc:
            _log(exc)
            raise LLMRateLimitError() from exc
        except anthropic.BadRequestError as exc:
            _log(exc)
            raise LLMResponseError(
                "The LLM provider did not accept the request. The server log has details."
            ) from exc
        except anthropic.APIError as exc:  # Server errors, timeouts and network failures.
            _log(exc)
            raise LLMUnavailableError() from exc


def _log(exc: anthropic.APIError) -> None:
    # The SDK's messages describe the problem and never include the API key.
    logger.warning(
        "Anthropic request failed: %s: %s (request_id=%s)",
        type(exc).__name__,
        exc.message,
        getattr(exc, "request_id", None),
    )
