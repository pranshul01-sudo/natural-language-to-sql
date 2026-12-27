"""Turns the LLM_PROVIDER setting into a provider. The only place that knows them all."""

from app.config import Settings
from app.llm.anthropic_provider import AnthropicProvider
from app.llm.mock_provider import MockProvider
from app.llm.provider import LLMProvider


def create_provider(settings: Settings) -> LLMProvider:
    if settings.llm_provider == "anthropic":
        key = settings.anthropic_api_key.get_secret_value()
        return AnthropicProvider(
            model=settings.anthropic_model,
            # With None, the SDK looks for credentials in the environment itself.
            api_key=key or None,
            timeout_seconds=settings.llm_timeout_seconds,
        )
    return MockProvider()
