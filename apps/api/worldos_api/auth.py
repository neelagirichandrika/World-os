"""Authentication.

Public demo (WORLDOS_PUBLIC_DEMO=true, cognito mode only): a request with no Authorization header
acts as DEMO_VISITOR, a read-only anonymous user (see public_demo.py and services.py).

Two modes (WORLDOS_AUTH_MODE):
- `dev`: a fixed local user, optionally overridden by the `X-Dev-User` header so tests can check
  isolation between users. Refused outside env=local (see config.py).
- `cognito`: `Authorization: Bearer <access token>` issued by an Amazon Cognito user pool. The
  token is verified locally against the pool's published signing keys (JWKS): RS256 only,
  signature, `iss`, `exp`, `token_use == "access"` and `client_id` equal to the configured app
  client. No AWS credentials are needed for this; only the pool id and app client id.

The key set is injectable (`create_app(..., jwks=...)`), so tests sign tokens with a locally
generated key and never contact AWS. Verification against a real Cognito pool has not been run.
"""

import re
from dataclasses import dataclass
from typing import Any, Protocol

import jwt
from fastapi import Request

from worldos_api.errors import ProblemError

_DEV_USER = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
_BEARER = re.compile(r"^Bearer ([A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+)$")
_SUB = re.compile(r"^[A-Za-z0-9_.:@-]{1,128}$")
MAX_TOKEN_CHARS = 8192


@dataclass(frozen=True)
class User:
    sub: str
    # True only for the public-demo visitor (no Authorization header, WORLDOS_PUBLIC_DEMO on).
    # Services give this user an implied viewer role on the demo world and refuse every write.
    anonymous: bool = False


# Not a valid X-Dev-User value (colon) and not a Cognito sub (those are UUIDs).
DEMO_VISITOR = User(sub="public:visitor", anonymous=True)


class SigningKeys(Protocol):
    """Returns the public key for a token's `kid`. Raises KeyError for an unknown kid and
    ConnectionError when the key set cannot be fetched."""

    def key_for(self, kid: str) -> Any: ...


class CognitoJwks:
    """Fetches and caches the user pool's JWKS (https://cognito-idp.<region>.amazonaws.com/
    <pool>/.well-known/jwks.json). Network access happens on first use, not at startup."""

    def __init__(self, url: str) -> None:
        self._client = jwt.PyJWKClient(url, cache_keys=True, lifespan=3600, timeout=5)

    def key_for(self, kid: str) -> Any:
        try:
            for key in self._client.get_signing_keys():
                if key.key_id == kid:
                    return key.key
        except jwt.PyJWKClientConnectionError as exc:
            raise ConnectionError("cannot fetch signing keys") from exc
        except jwt.PyJWKClientError as exc:
            raise KeyError(kid) from exc
        raise KeyError(kid)


def _unauthorized(detail: str = "missing or invalid access token") -> ProblemError:
    return ProblemError(
        401,
        "unauthenticated",  # the stable code in docs/API_CONTRACT.md
        detail,
        headers={"WWW-Authenticate": 'Bearer realm="worldos"'},
    )


def verify_access_token(token: str, keys: SigningKeys, *, issuer: str, client_id: str) -> User:
    """Check a Cognito access token and return its user. Raises ProblemError (401 or 503)."""
    if len(token) > MAX_TOKEN_CHARS:
        raise _unauthorized()
    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError as exc:
        raise _unauthorized() from exc
    kid = header.get("kid")
    if header.get("alg") != "RS256" or not isinstance(kid, str) or not kid:
        raise _unauthorized()
    try:
        key = keys.key_for(kid)
    except KeyError as exc:
        raise _unauthorized() from exc
    except ConnectionError as exc:
        raise ProblemError(
            503, "auth_unavailable", "the identity provider could not be reached"
        ) from exc
    try:
        claims = jwt.decode(
            token,
            key,
            algorithms=["RS256"],
            issuer=issuer,
            options={"require": ["exp", "iss", "sub", "token_use"], "verify_aud": False},
            leeway=30,
        )
    except jwt.ExpiredSignatureError as exc:
        raise _unauthorized("access token has expired") from exc
    except jwt.PyJWTError as exc:
        raise _unauthorized() from exc
    # Cognito access tokens carry `client_id` instead of `aud`; ID tokens are not accepted.
    if claims.get("token_use") != "access" or claims.get("client_id") != client_id:
        raise _unauthorized()
    sub = claims.get("sub")
    if not isinstance(sub, str) or not _SUB.match(sub):
        raise _unauthorized()
    return User(sub=sub)


def current_user(request: Request) -> User:
    settings = request.app.state.settings
    if settings.auth_mode == "dev":
        sub = request.headers.get("x-dev-user", "dev-user")
        if not _DEV_USER.match(sub):
            raise ProblemError(400, "bad_request", "invalid X-Dev-User header")
        return User(sub=sub)

    # Public demo: only a request that sends no Authorization header at all. A request with a
    # header (even an empty or malformed one) is always verified below, so a bad or expired token
    # is a 401 and never silently becomes demo access.
    if settings.public_demo and "authorization" not in request.headers:
        return DEMO_VISITOR

    keys: SigningKeys | None = request.app.state.jwks
    if keys is None or not settings.cognito_user_pool_id or not settings.cognito_app_client_id:
        raise ProblemError(
            503,
            "auth_not_configured",
            "Authentication is not configured on this server. Set WORLDOS_COGNITO_USER_POOL_ID "
            "and WORLDOS_COGNITO_APP_CLIENT_ID, or WORLDOS_AUTH_MODE=dev for local use.",
        )
    match = _BEARER.match(request.headers.get("authorization", ""))
    if match is None:
        raise _unauthorized()
    return verify_access_token(
        match.group(1),
        keys,
        issuer=settings.cognito_issuer,
        client_id=settings.cognito_app_client_id,
    )
