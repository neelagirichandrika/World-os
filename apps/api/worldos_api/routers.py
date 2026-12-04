"""HTTP routes. Parse with contract models, call a service, return contract models."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from worldos_contracts import (
    AiQueryRequest,
    AiQueryResponse,
    AssetImportResult,
    EntityCreate,
    Member,
    MemberUpdate,
    Page,
    QueryResult,
    Simulation,
    SimulationRequest,
    SpatialEntity,
    SpatialQuery,
    World,
    WorldChange,
    WorldCreate,
    WorldUpdate,
    Zone,
    ZoneCreate,
)

from worldos_api.ai import AiQueryService
from worldos_api.auth import User, current_user
from worldos_api.errors import ProblemError
from worldos_api.pagination import DEFAULT_LIMIT, MAX_LIMIT
from worldos_api.repository import EntityFilter
from worldos_api.services import WorldService

router = APIRouter()
CurrentUser = Annotated[User, Depends(current_user)]
Limit = Annotated[int, Query(ge=1, le=MAX_LIMIT)]
Cursor = Annotated[str | None, Query(max_length=200)]


def service(request: Request) -> WorldService:
    svc: WorldService = request.app.state.service
    return svc


Svc = Annotated[WorldService, Depends(service)]


def ai_service(request: Request) -> AiQueryService:
    svc: AiQueryService = request.app.state.ai
    return svc


Ai = Annotated[AiQueryService, Depends(ai_service)]


@router.get("/health", tags=["system"])
def health(request: Request) -> dict[str, str]:
    # `ai` says whether a language model is configured, so clients can tell "route exists" from
    # "route works". It reveals no provider, model or URL.
    ai = "ready" if request.app.state.ai.configured else "not_configured"
    body = {"status": "ok", "env": request.app.state.settings.env, "ai": ai}
    # The public demo world is public by design, so its id may be announced here.
    demo = request.app.state.service.demo_world_id
    if demo is not None:
        body["public_demo"] = "enabled"
        body["demo_world_id"] = str(demo)
    return body


@router.post("/worlds", response_model=World, status_code=201, tags=["worlds"])
def create_world(
    body: WorldCreate, user: CurrentUser, svc: Svc, request: Request, response: Response
) -> World:
    world = svc.create_world(body, user)
    prefix = request.app.state.settings.api_prefix
    response.headers["Location"] = f"{prefix}/worlds/{world.id}"
    return world


@router.get("/worlds", response_model=Page[World], tags=["worlds"])
def list_worlds(
    user: CurrentUser,
    svc: Svc,
    limit: Limit = DEFAULT_LIMIT,
    cursor: Cursor = None,
    status: Literal["created", "processing", "ready", "failed"] | None = None,
) -> Page[World]:
    items, nxt = svc.list_worlds(user, status=status, limit=limit, cursor=cursor)
    return Page[World](items=items, next_cursor=nxt)


@router.get("/worlds/{world_id}", response_model=World, tags=["worlds"])
def get_world(world_id: UUID, user: CurrentUser, svc: Svc) -> World:
    return svc.get_world(world_id, user)


@router.patch("/worlds/{world_id}", response_model=World, tags=["worlds"])
def rename_world(world_id: UUID, body: WorldUpdate, user: CurrentUser, svc: Svc) -> World:
    return svc.rename_world(world_id, body, user)


@router.delete("/worlds/{world_id}", status_code=204, tags=["worlds"])
def delete_world(world_id: UUID, user: CurrentUser, svc: Svc) -> Response:
    svc.delete_world(world_id, user)
    return Response(status_code=204)


@router.get("/worlds/{world_id}/versions", response_model=Page[WorldChange], tags=["worlds"])
def list_versions(
    world_id: UUID, user: CurrentUser, svc: Svc, limit: Limit = DEFAULT_LIMIT, cursor: Cursor = None
) -> Page[WorldChange]:
    """Change log, newest first. Restoring an old version is not implemented."""
    items, nxt = svc.list_changes(world_id, user, limit=limit, cursor=cursor)
    return Page[WorldChange](items=items, next_cursor=nxt)


MemberSub = Annotated[str, Path(pattern=r"^[A-Za-z0-9_.:@-]{1,128}$")]


@router.get("/worlds/{world_id}/members", response_model=list[Member], tags=["members"])
def list_members(world_id: UUID, user: CurrentUser, svc: Svc) -> list[Member]:
    return svc.list_members(world_id, user)


@router.put("/worlds/{world_id}/members/{user_sub}", response_model=Member, tags=["members"])
def set_member(
    world_id: UUID, user_sub: MemberSub, body: MemberUpdate, user: CurrentUser, svc: Svc
) -> Member:
    return svc.set_member(world_id, user_sub, body, user)


@router.delete("/worlds/{world_id}/members/{user_sub}", status_code=204, tags=["members"])
def remove_member(world_id: UUID, user_sub: MemberSub, user: CurrentUser, svc: Svc) -> Response:
    svc.remove_member(world_id, user_sub, user)
    return Response(status_code=204)


@router.post(
    "/worlds/{world_id}/entities", response_model=SpatialEntity, status_code=201, tags=["entities"]
)
def create_entity(world_id: UUID, body: EntityCreate, user: CurrentUser, svc: Svc) -> SpatialEntity:
    return svc.create_entity(world_id, body, user)


@router.get("/worlds/{world_id}/entities", response_model=Page[SpatialEntity], tags=["entities"])
def list_entities(
    world_id: UUID,
    user: CurrentUser,
    svc: Svc,
    entity_type: Annotated[list[str] | None, Query(max_length=20)] = None,
    name_contains: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    min_confidence: Annotated[float | None, Query(ge=0, le=1)] = None,
    source: Literal["gltf_node", "rule", "vision", "user", "import"] | None = None,
    bbox: Annotated[str | None, Query(max_length=200)] = None,
    limit: Limit = DEFAULT_LIMIT,
    cursor: Cursor = None,
) -> Page[SpatialEntity]:
    if bbox is not None:
        raise ProblemError(
            501, "not_implemented", "the bbox filter arrives with the PostGIS repository"
        )
    flt = EntityFilter(
        entity_types=tuple(t.strip().casefold() for t in entity_type or ()),
        name_contains=name_contains,
        min_confidence=min_confidence,
        source=source,
    )
    items, nxt = svc.list_entities(world_id, user, flt, limit=limit, cursor=cursor)
    return Page[SpatialEntity](items=items, next_cursor=nxt)


@router.post("/worlds/{world_id}/zones", response_model=Zone, status_code=201, tags=["zones"])
def create_zone(world_id: UUID, body: ZoneCreate, user: CurrentUser, svc: Svc) -> Zone:
    return svc.create_zone(world_id, body, user)


@router.get("/worlds/{world_id}/zones", response_model=Page[Zone], tags=["zones"])
def list_zones(
    world_id: UUID, user: CurrentUser, svc: Svc, limit: Limit = DEFAULT_LIMIT, cursor: Cursor = None
) -> Page[Zone]:
    items, nxt = svc.list_zones(world_id, user, limit=limit, cursor=cursor)
    return Page[Zone](items=items, next_cursor=nxt)


@router.post("/worlds/{world_id}/queries", response_model=QueryResult, tags=["queries"])
def run_query(world_id: UUID, query: SpatialQuery, user: CurrentUser, svc: Svc) -> QueryResult:
    return svc.run_query(world_id, query, user)


@router.post(
    "/worlds/{world_id}/simulations",
    response_model=Simulation,
    status_code=201,
    tags=["simulations"],
)
def run_simulation(
    world_id: UUID,
    body: SimulationRequest,
    user: CurrentUser,
    svc: Svc,
    request: Request,
    response: Response,
) -> Simulation:
    sim = svc.run_simulation(world_id, body, user)
    prefix = request.app.state.settings.api_prefix
    response.headers["Location"] = f"{prefix}/worlds/{world_id}/simulations/{sim.scenario_id}"
    return sim


@router.get("/worlds/{world_id}/simulations", response_model=Page[Simulation], tags=["simulations"])
def list_simulations(
    world_id: UUID, user: CurrentUser, svc: Svc, limit: Limit = DEFAULT_LIMIT, cursor: Cursor = None
) -> Page[Simulation]:
    items, nxt = svc.list_simulations(world_id, user, limit=limit, cursor=cursor)
    return Page[Simulation](items=items, next_cursor=nxt)


@router.get(
    "/worlds/{world_id}/simulations/{scenario_id}",
    response_model=Simulation,
    tags=["simulations"],
)
def get_simulation(world_id: UUID, scenario_id: UUID, user: CurrentUser, svc: Svc) -> Simulation:
    return svc.get_simulation(world_id, scenario_id, user)


@router.post(
    "/worlds/{world_id}/assets",
    response_model=AssetImportResult,
    status_code=201,
    tags=["assets"],
)
async def import_asset(
    world_id: UUID, request: Request, user: CurrentUser, svc: Svc
) -> AssetImportResult:
    """Import a GLB (`model/gltf-binary`) or a self-contained .gltf (`model/gltf+json`) sent as
    the raw request body.

    Local-mode upload. The size is checked from the declared length first and again while
    reading, so an oversized body is never held in memory. Parsing happens in a child process.
    """
    media = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if media in ("model/gltf-binary", "application/octet-stream"):
        kind: Literal["glb", "gltf"] = "glb"
        limit = request.app.state.settings.max_glb_bytes
    elif media == "model/gltf+json":
        kind = "gltf"
        limit = request.app.state.settings.max_gltf_bytes
    else:
        raise ProblemError(
            415,
            "unsupported_media_type",
            "send a GLB as model/gltf-binary or a .gltf as model/gltf+json",
        )
    declared = request.headers.get("content-length", "")
    if not declared.isdigit() or int(declared) > limit:
        raise ProblemError(413, "payload_too_large", f"{kind} files may be at most {limit} bytes")
    chunks: list[bytes] = []
    received = 0
    async for chunk in request.stream():
        received += len(chunk)
        if received > limit:
            raise ProblemError(
                413, "payload_too_large", f"{kind} files may be at most {limit} bytes"
            )
        chunks.append(chunk)
    data = b"".join(chunks)
    return await run_in_threadpool(svc.import_glb, world_id, data, user, kind)


@router.post("/worlds/{world_id}/ai-query", response_model=AiQueryResponse, tags=["queries"])
def ai_query(world_id: UUID, body: AiQueryRequest, user: CurrentUser, ai: Ai) -> AiQueryResponse:
    return ai.ask(world_id, body, user)
