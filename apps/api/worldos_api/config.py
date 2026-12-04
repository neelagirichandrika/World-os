import re
from functools import lru_cache
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All configuration comes from WORLDOS_* environment variables. No secrets have defaults."""

    model_config = SettingsConfigDict(env_prefix="WORLDOS_", env_file=".env", extra="ignore")

    env: Literal["local", "staging", "prod"] = "local"
    api_prefix: str = "/api/v1"

    # Origins allowed by CORS. Explicit list, never "*".
    cors_origins: list[str] = ["http://localhost:5173"]

    database_url: str = "postgresql+psycopg://worldos:worldos@localhost:5432/worldos"

    # Where worlds are stored. "memory" loses everything on restart (tests). "sqlite" keeps
    # worlds, entities, zones and simulations in a local file. PostgreSQL/PostGIS is specified
    # (docs/DATA_MODEL.md) but not implemented.
    storage_backend: Literal["memory", "sqlite"] = "memory"
    sqlite_path: str = "./data/worldos.db"

    # Storage. endpoint_url is only set for local MinIO. In AWS leave it empty and use the
    # task role.
    s3_bucket: str = "worldos-assets-local"
    s3_endpoint_url: str | None = None
    aws_region: str = "us-east-1"
    presign_ttl_seconds: int = 300

    # Auth. "dev" accepts a fixed local user and is refused outside env=local.
    auth_mode: Literal["cognito", "dev"] = "cognito"
    # Cognito: ids only, no secrets. The pool id looks like "eu-west-1_AbC123xyz"; its region is
    # the part before the underscore.
    cognito_user_pool_id: str = ""
    cognito_app_client_id: str = ""

    @property
    def cognito_issuer(self) -> str:
        region = self.cognito_user_pool_id.split("_", 1)[0]
        return f"https://cognito-idp.{region}.amazonaws.com/{self.cognito_user_pool_id}"

    # Upload limits (bytes).
    max_glb_bytes: int = 200 * 1024 * 1024
    max_gltf_bytes: int = 20 * 1024 * 1024  # .gltf JSON, embedded data: buffers included
    max_splat_bytes: int = 400 * 1024 * 1024

    # AI. "none" disables /ai-query (it answers 503 llm_not_configured). "openai_compatible"
    # talks to any server implementing the OpenAI Chat Completions API (OpenAI, Ollama, vLLM,
    # LM Studio, hosted gateways). The key is optional for local servers.
    llm_provider: Literal["none", "openai_compatible"] = "none"
    llm_base_url: str = "https://api.openai.com/v1"
    llm_model: str = ""
    llm_api_key: SecretStr | None = None
    llm_timeout_s: float = Field(default=30.0, gt=0, le=300)
    # Passed through as `reasoning_effort` (for example "none" to turn off a local model's
    # thinking phase, which otherwise makes replies 30x slower). Empty = not sent.
    llm_reasoning_effort: str = ""
    ai_query_rate_per_minute: int = Field(default=10, ge=1, le=1000)

    # Read-only public demo (public_demo.py). Off by default. When on, requests without an
    # Authorization header in cognito mode act as an anonymous visitor who can read and query the
    # SYNTHETIC factory and run simulations that are not saved; nothing else. It never enables
    # dev auth and never changes how requests with a token are checked.
    public_demo: bool = False
    # One shared budget for all anonymous queries and simulations (client addresses behind a
    # proxy can be spoofed, so there is no per-address limit).
    public_demo_rate_per_minute: int = Field(default=60, ge=1, le=10_000)
    default_rate_per_minute: int = 120

    # Spatial execution limits.
    query_timeout_ms: int = 5000

    @model_validator(mode="after")
    def _guard(self) -> "Settings":
        if self.auth_mode == "dev" and self.env != "local":
            raise ValueError("auth_mode=dev is only allowed when env=local")
        if "*" in self.cors_origins:
            raise ValueError("wildcard CORS origins are not allowed")
        if self.public_demo and self.auth_mode != "cognito":
            # In dev mode every request is a dev user, so the demo visitor could never apply;
            # the public demo is meant for servers that keep real authentication on.
            raise ValueError("WORLDOS_PUBLIC_DEMO requires WORLDOS_AUTH_MODE=cognito")
        if self.cognito_user_pool_id and not re.fullmatch(
            r"[a-z]{2}(-[a-z]+)+-\d_[A-Za-z0-9]+", self.cognito_user_pool_id
        ):
            raise ValueError("WORLDOS_COGNITO_USER_POOL_ID must look like 'eu-west-1_AbC123'")
        if self.cognito_app_client_id and not re.fullmatch(
            r"[A-Za-z0-9]{1,128}", self.cognito_app_client_id
        ):
            raise ValueError("WORLDOS_COGNITO_APP_CLIENT_ID must be alphanumeric")
        if self.llm_provider == "openai_compatible":
            if not self.llm_model.strip():
                raise ValueError("WORLDOS_LLM_MODEL is required when WORLDOS_LLM_PROVIDER is set")
            url = urlparse(self.llm_base_url)
            local = url.hostname in ("localhost", "127.0.0.1", "::1")
            if url.scheme not in ("http", "https") or not url.hostname:
                raise ValueError("WORLDOS_LLM_BASE_URL must be an http(s) URL")
            if url.scheme == "http" and not local:
                # Never send prompts or a key in clear text over the network.
                raise ValueError("WORLDOS_LLM_BASE_URL must use https unless it is localhost")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
