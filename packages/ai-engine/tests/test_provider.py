"""OpenAI-compatible adapter, exercised against a mocked HTTP transport (no network)."""

import json

import httpx
import pytest
from worldos_ai import ProviderRateLimited, ProviderUnavailable
from worldos_ai.providers import OpenAICompatibleProvider

KEY = "sk-test-NOT-A-REAL-KEY-123456"


def provider(handler, **kw):  # type: ignore[no-untyped-def]
    return OpenAICompatibleProvider(
        base_url="http://llm.local/v1/",
        model="m1",
        transport=httpx.MockTransport(handler),
        **kw,
    )


def ok(content: str = '{"a":1}', **extra: object) -> httpx.Response:
    body = {
        "model": "m1-2025",
        "choices": [{"message": {"content": content}}],
        "usage": {"prompt_tokens": 12, "completion_tokens": 3},
        **extra,
    }
    return httpx.Response(200, json=body)


def test_successful_call_sends_the_expected_request_and_parses_usage():
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        return ok()

    reply = provider(handler, api_key=KEY, reasoning_effort="none").complete(
        system="sys", user="usr", json_mode=True, max_tokens=50
    )
    assert reply.text == '{"a":1}' and reply.model == "m1-2025"
    assert (reply.prompt_tokens, reply.completion_tokens) == (12, 3)
    assert seen["url"] == "http://llm.local/v1/chat/completions"
    assert seen["auth"] == f"Bearer {KEY}"
    body = seen["body"]
    assert isinstance(body, dict)
    assert body["temperature"] == 0 and body["max_tokens"] == 50
    assert body["response_format"] == {"type": "json_object"}
    assert body["reasoning_effort"] == "none"
    assert [m["role"] for m in body["messages"]] == ["system", "user"]


def test_plain_text_mode_and_no_key_sends_no_auth_header():
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        return ok("hello")

    provider(handler).complete(system="s", user="u", json_mode=False, max_tokens=10)
    assert seen["auth"] is None
    assert isinstance(seen["body"], dict) and "response_format" not in seen["body"]
    assert "reasoning_effort" not in seen["body"]


def test_rate_limit_carries_retry_after():
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"retry-after": "12"}, text="slow down")

    with pytest.raises(ProviderRateLimited) as err:
        provider(handler).complete(system="s", user="u", json_mode=True, max_tokens=5)
    assert err.value.retry_after_s == 12

    def hostile(_: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"retry-after": "999999999"})

    with pytest.raises(ProviderRateLimited) as err2:
        provider(hostile).complete(system="s", user="u", json_mode=True, max_tokens=5)
    assert err2.value.retry_after_s is None  # absurd values are ignored


@pytest.mark.parametrize("status", [401, 403, 500, 502, 503, 400, 404])
def test_error_statuses_become_unavailable_without_leaking_provider_text(status: int):
    body = f"internal detail {KEY} do not show"

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(status, text=body)

    with pytest.raises(ProviderUnavailable) as err:
        provider(handler, api_key=KEY).complete(system="s", user="u", json_mode=True, max_tokens=5)
    assert KEY not in str(err.value) and "internal detail" not in str(err.value)


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, text="<html>not json</html>"),
        httpx.Response(200, json={"choices": []}),
        httpx.Response(200, json={"error": "x"}),
        httpx.Response(200, json={"choices": [{"message": {"content": None}}]}),
        httpx.Response(200, json={"choices": [{"message": {"content": 42}}]}),
        httpx.Response(200, json={"choices": [{"message": {"content": "x" * 40_000}}]}),
    ],
)
def test_unusable_responses_are_rejected(response: httpx.Response):
    with pytest.raises(ProviderUnavailable):
        provider(lambda _: response).complete(system="s", user="u", json_mode=True, max_tokens=5)


def test_network_failures_and_timeouts_become_unavailable():
    def timeout(_: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow")

    def refused(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    for handler in (timeout, refused):
        with pytest.raises(ProviderUnavailable):
            provider(handler).complete(system="s", user="u", json_mode=True, max_tokens=5)


def test_missing_usage_is_tolerated():
    reply = provider(
        lambda _: httpx.Response(200, json={"choices": [{"message": {"content": "hi"}}]})
    ).complete(system="s", user="u", json_mode=False, max_tokens=5)
    assert reply.text == "hi" and reply.prompt_tokens is None and reply.model == "m1"


def test_a_model_name_is_required():
    with pytest.raises(ValueError):
        OpenAICompatibleProvider(base_url="http://x/v1", model="")
