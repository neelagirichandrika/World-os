"""Builds the configured LLM provider. The only place that reads LLM credentials."""

from worldos_ai import LLMProvider
from worldos_ai.providers import OpenAICompatibleProvider

from worldos_api.config import Settings


def build_provider(settings: Settings) -> LLMProvider | None:
    if settings.llm_provider == "none":
        return None
    key = settings.llm_api_key.get_secret_value() if settings.llm_api_key else None
    return OpenAICompatibleProvider(
        base_url=settings.llm_base_url,
        model=settings.llm_model,
        api_key=key or None,
        timeout_s=settings.llm_timeout_s,
        reasoning_effort=settings.llm_reasoning_effort or None,
    )
