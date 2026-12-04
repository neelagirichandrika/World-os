import re
import uuid
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from worldos_ai import LLMProvider

from worldos_api.ai import AiQueryService
from worldos_api.auth import CognitoJwks, SigningKeys
from worldos_api.config import Settings, get_settings
from worldos_api.errors import ProblemError, install_error_handlers, problem_response
from worldos_api.llm import build_provider
from worldos_api.public_demo import seed_public_demo
from worldos_api.repository import InMemoryRepository, WorldRepository
from worldos_api.routers import router
from worldos_api.services import WorldService
from worldos_api.sqlite_repository import SqliteRepository

MAX_BODY_BYTES = 1024 * 1024  # uploads go to object storage, never through the API
_REQUEST_ID = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")


def create_app(
    settings: Settings | None = None,
    repository: WorldRepository | None = None,
    llm: LLMProvider | None = None,
    jwks: SigningKeys | None = None,
) -> FastAPI:
    """`llm` and `jwks` let tests inject a provider and signing keys; production builds them from
    settings (the Cognito key set is fetched on first use)."""
    settings = settings or get_settings()
    prefix = settings.api_prefix
    app = FastAPI(
        title="WORLDOS API",
        version="0.1.0",
        openapi_url=f"{prefix}/openapi.json",
        docs_url=f"{prefix}/docs",
        redoc_url=None,
    )
    app.state.settings = settings
    if jwks is None and settings.auth_mode == "cognito" and settings.cognito_user_pool_id:
        jwks = CognitoJwks(f"{settings.cognito_issuer}/.well-known/jwks.json")
    app.state.jwks = jwks
    if repository is None:
        repository = (
            SqliteRepository(settings.sqlite_path)
            if settings.storage_backend == "sqlite"
            else InMemoryRepository()
        )
    app.state.service = WorldService(repository, settings)
    if settings.public_demo:
        # Idempotent: an existing demo world is left exactly as stored.
        app.state.service.demo_world_id = seed_public_demo(repository)
    app.state.ai = AiQueryService(app.state.service, llm or build_provider(settings), settings)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID", "Location"],
        allow_credentials=False,
    )

    @app.middleware("http")
    async def request_context(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        supplied = request.headers.get("x-request-id", "")
        request.state.request_id = supplied if _REQUEST_ID.match(supplied) else uuid.uuid4().hex
        declared = request.headers.get("content-length")
        # Only the import route may carry a large body (its handler enforces the per-kind limit).
        is_import = request.method == "POST" and request.url.path.endswith("/assets")
        cap = settings.max_glb_bytes if is_import else MAX_BODY_BYTES
        if declared is not None and (not declared.isdigit() or int(declared) > cap):
            response: Response = problem_response(
                request, ProblemError(413, "payload_too_large", "request body is too large")
            )
        else:
            response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["X-API-Version"] = "1"
        return response

    install_error_handlers(app)
    app.include_router(router, prefix=prefix)
    return app


app = create_app()
