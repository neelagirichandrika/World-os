"""Cognito access-token verification, with locally generated RSA keys (no AWS)."""

import base64
import json
import time
from collections.abc import Iterator
from typing import Any

import jwt
import pytest
from api_helpers import P
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from pydantic import ValidationError
from worldos_api.config import Settings
from worldos_api.main import create_app

POOL = "eu-west-1_TestPool1"
CLIENT = "testclient123"
ISSUER = f"https://cognito-idp.eu-west-1.amazonaws.com/{POOL}"


def _key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


SIGNING = _key()
OTHER = _key()


class StaticKeys:
    def __init__(self, keys: dict[str, Any], *, down: bool = False) -> None:
        self.keys = keys
        self.down = down
        self.calls = 0

    def key_for(self, kid: str) -> Any:
        self.calls += 1
        if self.down:
            raise ConnectionError("down")
        return self.keys[kid]


def token(**overrides: Any) -> str:
    now = int(time.time())
    claims: dict[str, Any] = {
        "sub": "8f2c-user-1",
        "iss": ISSUER,
        "client_id": CLIENT,
        "token_use": "access",
        "exp": now + 600,
        "iat": now,
    }
    headers = {"kid": overrides.pop("_kid", "k1")}
    key = overrides.pop("_key", SIGNING)
    alg = overrides.pop("_alg", "RS256")
    for name, value in overrides.items():
        if value is None:
            claims.pop(name, None)
        else:
            claims[name] = value
    return jwt.encode(claims, key, algorithm=alg, headers=headers)


def settings() -> Settings:
    return Settings(  # type: ignore[call-arg]
        env="prod",
        auth_mode="cognito",
        cognito_user_pool_id=POOL,
        cognito_app_client_id=CLIENT,
        _env_file=None,  # pyright: ignore[reportCallIssue]
    )


@pytest.fixture
def keys() -> StaticKeys:
    return StaticKeys({"k1": SIGNING.public_key()})


@pytest.fixture
def cog(keys: StaticKeys) -> Iterator[TestClient]:
    with TestClient(create_app(settings(), jwks=keys)) as c:
        yield c


def bearer(t: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {t}"}


def test_valid_token_is_accepted_and_scopes_data_to_the_user(cog: TestClient) -> None:
    r = cog.post(f"{P}/worlds", json={"name": "mine"}, headers=bearer(token()))
    assert r.status_code == 201, r.text
    wid = r.json()["id"]
    assert cog.get(f"{P}/worlds/{wid}", headers=bearer(token())).status_code == 200
    other = token(sub="someone-else")
    assert cog.get(f"{P}/worlds/{wid}", headers=bearer(other)).status_code == 404
    assert cog.get(f"{P}/worlds", headers=bearer(other)).json()["items"] == []


@pytest.mark.parametrize(
    "bad",
    [
        pytest.param(lambda: token(exp=int(time.time()) - 3600), id="expired"),
        pytest.param(lambda: token(iss="https://evil.example/pool"), id="wrong-issuer"),
        pytest.param(lambda: token(client_id="otherclient"), id="wrong-client"),
        pytest.param(lambda: token(token_use="id"), id="id-token"),  # noqa: S106 - claim, not a secret
        pytest.param(lambda: token(token_use=None), id="no-token-use"),
        pytest.param(lambda: token(exp=None), id="no-exp"),
        pytest.param(lambda: token(sub=None), id="no-sub"),
        pytest.param(lambda: token(sub="bad sub with spaces"), id="bad-sub"),
        pytest.param(lambda: token(_key=OTHER), id="wrong-signature"),
        pytest.param(lambda: token(_kid="unknown"), id="unknown-kid"),
        pytest.param(lambda: token(_alg="HS256", _key="k" * 32), id="hs256"),
    ],
)
def test_invalid_tokens_are_401(cog: TestClient, bad: Any) -> None:
    r = cog.get(f"{P}/worlds", headers=bearer(bad()))
    assert r.status_code == 401, r.text
    assert r.json()["code"] == "unauthenticated"
    assert r.headers["www-authenticate"].startswith("Bearer")
    assert "Traceback" not in r.text


def test_alg_none_and_tampered_payload_are_rejected(cog: TestClient) -> None:
    good = token()
    head, body, sig = good.split(".")
    claims = json.loads(base64.urlsafe_b64decode(body + "=="))
    claims["sub"] = "admin"
    forged = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
    assert cog.get(f"{P}/worlds", headers=bearer(f"{head}.{forged}.{sig}")).status_code == 401
    none_head = base64.urlsafe_b64encode(b'{"alg":"none","kid":"k1"}').decode().rstrip("=")
    assert cog.get(f"{P}/worlds", headers=bearer(f"{none_head}.{body}.")).status_code == 401


@pytest.mark.parametrize(
    "header",
    [
        {},
        {"Authorization": "Basic dXNlcjpwYXNz"},
        {"Authorization": "Bearer not-a-jwt"},
        {"Authorization": "Bearer " + "a" * 9000 + ".b.c"},
        {"X-Dev-User": "alice"},  # dev header means nothing in cognito mode
    ],
)
def test_missing_or_malformed_credentials_are_401(cog: TestClient, header: dict[str, str]) -> None:
    r = cog.get(f"{P}/worlds", headers=header)
    assert r.status_code == 401 and r.json()["code"] == "unauthenticated"


def test_key_set_outage_is_503_without_details() -> None:
    down = StaticKeys({}, down=True)
    with TestClient(create_app(settings(), jwks=down)) as c:
        r = c.get(f"{P}/worlds", headers=bearer(token()))
    assert r.status_code == 503 and r.json()["code"] == "auth_unavailable"
    assert "down" not in r.text


def test_health_needs_no_token(cog: TestClient) -> None:
    assert cog.get(f"{P}/health").status_code == 200


def test_issuer_is_derived_from_the_pool_id() -> None:
    assert settings().cognito_issuer == ISSUER


@pytest.mark.parametrize(
    "field", [{"cognito_user_pool_id": "not a pool"}, {"cognito_app_client_id": "has spaces"}]
)
def test_bad_cognito_ids_are_refused_at_startup(field: dict[str, str]) -> None:
    with pytest.raises(ValidationError):
        Settings(auth_mode="cognito", _env_file=None, **field)  # type: ignore[call-arg, arg-type]
