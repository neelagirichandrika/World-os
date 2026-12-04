"""RFC 9457 problem+json errors with stable codes (docs/API_CONTRACT.md)."""

import logging
from collections.abc import Sequence
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from worldos_contracts import Candidate, FieldError, Problem
from worldos_spatial import (
    AmbiguousReference,
    InvalidGeometry,
    InvalidQuery,
    InvalidRadius,
    LimitExceeded,
    MissingGeometry,
    ReferenceNotFound,
    SpatialError,
    UnsupportedQueryType,
)

log = logging.getLogger("worldos.api")

PROBLEM_JSON = "application/problem+json"

_TITLES = {
    400: "Bad request",
    401: "Authentication required",
    403: "Forbidden",
    404: "Not found",
    405: "Method not allowed",
    409: "Conflict",
    413: "Payload too large",
    422: "Request validation failed",
    429: "Too many requests",
    500: "Internal error",
    501: "Not implemented",
    502: "Bad gateway",
    503: "Service unavailable",
}


class ProblemError(Exception):
    """Raise anywhere in the API to produce a problem+json response."""

    def __init__(
        self,
        status: int,
        code: str,
        detail: str | None = None,
        *,
        errors: Sequence[FieldError] = (),
        candidates: Sequence[Candidate] = (),
        title: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(detail or code)
        self.status = status
        self.code = code
        self.detail = detail
        self.errors = list(errors)
        self.candidates = list(candidates)
        self.title = title or _TITLES.get(status, "Error")
        self.headers = headers or {}


def request_id_of(request: Request) -> str:
    return str(getattr(request.state, "request_id", "unknown"))


def problem_response(request: Request, err: ProblemError) -> JSONResponse:
    body = Problem(
        type=f"urn:worldos:error:{err.code}",
        title=err.title,
        status=err.status,
        detail=err.detail,
        code=err.code,
        request_id=request_id_of(request),
        errors=err.errors,
        candidates=err.candidates,
    )
    return JSONResponse(
        body.model_dump(mode="json"),
        status_code=err.status,
        media_type=PROBLEM_JSON,
        headers=err.headers or None,
    )


def _field(loc: Sequence[Any]) -> str:
    parts = [str(p) for p in loc if p not in ("body", "query", "path")]
    return ".".join(parts) or "(body)"


def _spatial_to_problem(exc: SpatialError) -> ProblemError:
    if isinstance(exc, AmbiguousReference):
        return ProblemError(
            422,
            "ambiguous_reference",
            f"{exc.kind} reference {exc.value!r} matches several objects; use an id",
            candidates=exc.candidates,
        )
    if isinstance(exc, ReferenceNotFound):
        return ProblemError(422, "reference_not_found", str(exc))
    if isinstance(exc, UnsupportedQueryType):
        return ProblemError(501, "not_implemented", str(exc))
    if isinstance(exc, MissingGeometry):
        return ProblemError(422, "missing_geometry", str(exc))
    if isinstance(exc, InvalidGeometry):
        return ProblemError(422, "invalid_geometry", str(exc))
    if isinstance(exc, LimitExceeded):
        return ProblemError(422, "limit_exceeded", str(exc))
    if isinstance(exc, InvalidQuery):
        return ProblemError(422, "invalid_query", str(exc))
    if isinstance(exc, InvalidRadius):
        return ProblemError(422, "validation_failed", str(exc))
    log.error("unexpected spatial error: %s", exc)
    return ProblemError(500, "internal_error")


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ProblemError)
    async def _problem(request: Request, exc: ProblemError) -> JSONResponse:
        return problem_response(request, exc)

    @app.exception_handler(SpatialError)
    async def _spatial(request: Request, exc: SpatialError) -> JSONResponse:
        return problem_response(request, _spatial_to_problem(exc))

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [
            FieldError(field=_field(e["loc"]), message=str(e["msg"]), code=str(e["type"]))
            for e in exc.errors()
        ]
        detail = errors[0].message if errors else None
        return problem_response(
            request, ProblemError(422, "validation_failed", detail, errors=errors)
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
        return problem_response(request, ProblemError(exc.status_code, code, str(exc.detail)))

    @app.exception_handler(Exception)
    async def _unexpected(request: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled error (request %s)", request_id_of(request))
        return problem_response(request, ProblemError(500, "internal_error"))
