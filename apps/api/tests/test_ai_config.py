"""LLM settings validation and the rate limiter."""

import pytest
from pydantic import SecretStr, ValidationError
from worldos_api.config import Settings
from worldos_api.llm import build_provider
from worldos_api.ratelimit import SlidingWindowLimiter


def settings(**kw: object) -> Settings:
    return Settings(_env_file=None, **kw)  # type: ignore[call-arg, arg-type]


def test_defaults_have_no_provider_and_no_credentials():
    s = settings()
    assert s.llm_provider == "none" and s.llm_api_key is None and build_provider(s) is None


def test_provider_needs_a_model():
    with pytest.raises(ValidationError, match="WORLDOS_LLM_MODEL"):
        settings(llm_provider="openai_compatible", llm_model="  ")


@pytest.mark.parametrize(
    "url",
    ["http://api.example.com/v1", "ftp://x/v1", "not a url", "https:///v1"],
)
def test_remote_urls_must_be_https(url: str):
    with pytest.raises(ValidationError):
        settings(llm_provider="openai_compatible", llm_model="m", llm_base_url=url)


@pytest.mark.parametrize(
    "url",
    ["http://localhost:11434/v1", "http://127.0.0.1:11434/v1", "https://api.openai.com/v1"],
)
def test_local_http_and_any_https_are_allowed(url: str):
    p = build_provider(settings(llm_provider="openai_compatible", llm_model="m", llm_base_url=url))
    assert p is not None and p.model == "m" and p.name == "openai_compatible"


def test_api_key_is_a_secret_and_never_printed():
    key = "sk-test-NOT-A-REAL-KEY-123456"
    s = settings(
        llm_provider="openai_compatible",
        llm_model="m",
        llm_api_key=SecretStr(key),
        llm_base_url="https://api.example.com/v1",
    )
    assert key not in repr(s) and key not in str(s) and key not in s.model_dump_json()
    assert build_provider(s) is not None


def test_key_can_come_from_the_environment(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("WORLDOS_LLM_PROVIDER", "openai_compatible")
    monkeypatch.setenv("WORLDOS_LLM_MODEL", "m")
    monkeypatch.setenv("WORLDOS_LLM_BASE_URL", "https://api.example.com/v1")
    monkeypatch.setenv("WORLDOS_LLM_API_KEY", "sk-test-from-env")
    s = settings()
    assert s.llm_api_key is not None and s.llm_api_key.get_secret_value() == "sk-test-from-env"


@pytest.mark.parametrize(
    "bad", [{"llm_timeout_s": 0}, {"llm_timeout_s": 9999}, {"ai_query_rate_per_minute": 0}]
)
def test_numeric_limits_are_bounded(bad: dict[str, float]):
    with pytest.raises(ValidationError):
        settings(**bad)


def test_unknown_provider_name_is_rejected():
    with pytest.raises(ValidationError):
        settings(llm_provider="skynet")


# ---------------------------------------------------------------- rate limiter
def test_limiter_allows_up_to_the_limit_then_reports_wait_time():
    now = [100.0]
    limiter = SlidingWindowLimiter(2, 60.0, clock=lambda: now[0])
    assert limiter.check("u") is None
    now[0] += 10
    assert limiter.check("u") is None
    now[0] += 10
    wait = limiter.check("u")
    assert wait == 40  # first hit at t=100 frees a slot at t=160; now is t=120
    now[0] += 40
    assert limiter.check("u") is None  # window moved on


def test_limiter_counts_users_separately_and_does_not_count_refusals():
    now = [0.0]
    limiter = SlidingWindowLimiter(1, 60.0, clock=lambda: now[0])
    assert limiter.check("a") is None
    assert limiter.check("b") is None
    assert limiter.check("a") is not None
    now[0] += 59
    assert limiter.check("a") == 1  # the refused attempt did not extend the window
    now[0] += 1
    assert limiter.check("a") is None
