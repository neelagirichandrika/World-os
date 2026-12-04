"""Provider-agnostic LLM interface.

The engine (interpret.py, explain.py) only sees this protocol, so a provider can be swapped by
configuration without touching the spatial engine or the API. Adapters live in providers/.
Provider output is untrusted text; callers validate it.
"""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class ProviderReply:
    text: str
    model: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


class LLMProvider(Protocol):
    name: str  # adapter name, e.g. "openai_compatible"
    model: str

    def complete(
        self, *, system: str, user: str, json_mode: bool, max_tokens: int
    ) -> ProviderReply:
        """One chat completion. Raises ProviderError subclasses on any failure."""
        ...


class ProviderError(Exception):
    """Base class. Messages are for logs only and never contain credentials or provider text."""

    code = "llm_unavailable"


class ProviderUnavailable(ProviderError):
    """Network error, timeout, authentication failure, 5xx, or an unusable response."""


class ProviderRateLimited(ProviderError):
    code = "llm_rate_limited"

    def __init__(self, message: str, retry_after_s: int | None = None) -> None:
        super().__init__(message)
        self.retry_after_s = retry_after_s
