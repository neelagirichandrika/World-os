"""Adapter for any server that implements the OpenAI Chat Completions API.

Works with OpenAI and with OpenAI-compatible servers (Ollama, vLLM, LM Studio and hosted
gateways). JSON mode uses `response_format: {"type": "json_object"}`; the reply is still
validated by the caller.
"""

import logging
from typing import Any

import httpx

from ..provider import ProviderRateLimited, ProviderReply, ProviderUnavailable

log = logging.getLogger("worldos.ai.provider")

MAX_REPLY_CHARS = 32_000


class OpenAICompatibleProvider:
    name = "openai_compatible"

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        api_key: str | None = None,
        timeout_s: float = 30.0,
        reasoning_effort: str | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if not model:
            raise ValueError("model is required")
        self.model = model
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._reasoning_effort = reasoning_effort
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        self._client = httpx.Client(
            headers=headers, timeout=httpx.Timeout(timeout_s), transport=transport
        )

    def complete(
        self, *, system: str, user: str, json_mode: bool, max_tokens: int
    ) -> ProviderReply:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0,
            "max_tokens": max_tokens,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        if self._reasoning_effort:
            body["reasoning_effort"] = self._reasoning_effort
        try:
            response = self._client.post(self._url, json=body)
        except httpx.TimeoutException as exc:
            raise ProviderUnavailable("provider timed out") from exc
        except httpx.HTTPError as exc:
            raise ProviderUnavailable(f"provider connection failed ({type(exc).__name__})") from exc

        status = response.status_code
        if status == 429:
            raise ProviderRateLimited("provider rate limit", _retry_after(response))
        if status in (401, 403):
            log.warning("LLM provider rejected the credentials (HTTP %s)", status)
            raise ProviderUnavailable(f"provider rejected credentials (HTTP {status})")
        if status >= 400:
            raise ProviderUnavailable(f"provider returned HTTP {status}")
        try:
            data = response.json()
            choice = data["choices"][0]
            content = choice["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ProviderUnavailable("provider response is not a chat completion") from exc
        if not isinstance(content, str):
            raise ProviderUnavailable("provider returned no text content")
        if len(content) > MAX_REPLY_CHARS:
            raise ProviderUnavailable("provider reply exceeds size limit")
        usage = data.get("usage") if isinstance(data, dict) else None
        usage = usage if isinstance(usage, dict) else {}
        return ProviderReply(
            text=content,
            model=str(data.get("model") or self.model),
            prompt_tokens=_int_or_none(usage.get("prompt_tokens")),
            completion_tokens=_int_or_none(usage.get("completion_tokens")),
        )

    def close(self) -> None:
        self._client.close()


def _retry_after(response: httpx.Response) -> int | None:
    value = response.headers.get("retry-after", "")
    return int(value) if value.isdigit() and int(value) <= 3600 else None


def _int_or_none(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None
