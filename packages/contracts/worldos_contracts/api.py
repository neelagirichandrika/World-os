"""HTTP envelopes shared by API and clients."""

from typing import Annotated, Generic, Literal, TypeVar
from uuid import UUID

from pydantic import AwareDatetime, Field

from .common import Contract, CoordinateSystem, EntityType, Metadata, Name, Vec3
from .query import SpatialQuery
from .world import World

T = TypeVar("T")


class Page(Contract, Generic[T]):
    items: list[T]
    next_cursor: str | None = None  # opaque. None = last page


class FieldError(Contract):
    field: str  # dotted path, e.g. "bounding_box.min"
    message: str
    code: str


class Candidate(Contract):
    id: UUID
    name: str
    entity_type: str | None = None


class Problem(Contract):
    """RFC 9457 problem details. Content-Type: application/problem+json."""

    type: str  # URN, e.g. "urn:worldos:error:validation_failed"
    title: str
    status: int
    detail: str | None = None
    code: str  # stable machine code, see docs/API_CONTRACT.md
    request_id: str
    errors: list[FieldError] = []
    candidates: list[Candidate] = []  # for code == "ambiguous_reference"


class WorldCreate(Contract):
    name: Name
    coordinate_system: CoordinateSystem = CoordinateSystem()
    metadata: Metadata = {}


class WorldUpdate(Contract):
    """Body of PATCH /worlds/{id}. Only the name can be changed."""

    name: Name


UserSub = Annotated[str, Field(pattern=r"^[A-Za-z0-9_.:@-]{1,128}$")]


class Member(Contract):
    """One user's access to a world. The owner is listed with role "owner"."""

    user_sub: UserSub  # the identity provider's user id (Cognito `sub`; the dev user name locally)
    role: Literal["owner", "editor", "viewer"]


class MemberUpdate(Contract):
    """Body of PUT /worlds/{id}/members/{user_sub}. Ownership cannot be granted."""

    role: Literal["editor", "viewer"]


class WorldChange(Contract):
    """One entry of a world's history (GET /worlds/{id}/versions), newest first.

    `world_version` is the world's version after the change. A rename does not change the
    version, so two entries can share one. This is a log; restoring an old version is not built.
    """

    world_version: int = Field(ge=1)
    change: Literal[
        "created", "entity_added", "zone_added", "assets_imported", "renamed", "simulated"
    ]
    detail: str | None = Field(default=None, max_length=300)
    user_sub: UserSub
    at: AwareDatetime


class AssetImportResult(Contract):
    """Response of POST /worlds/{id}/assets: what a GLB import added to the world."""

    entities_created: int = Field(ge=0)
    entities_without_geometry: int = Field(ge=0)  # created, but their bounds are unknown
    skipped: int = Field(ge=0)  # nodes ignored (invalid transform, over the entity limit)
    warnings: list[str] = []
    world: World


class ResultItem(Contract):
    entity_id: UUID
    name: str
    entity_type: EntityType
    distance_m: float | None = None
    position: Vec3
    confidence: float | None = None


class Marker(Contract):
    position: Vec3
    label: str | None = None
    entity_id: UUID | None = None


class QueryGeometry(Contract):
    route: list[Vec3] | None = None
    markers: list[Marker] = []
    zone_footprint: list[tuple[float, float]] | None = None


class Exclusion(Contract):
    entity_id: UUID
    reason: Literal["no_geometry", "low_confidence", "unknown_confidence"]


class QueryMethod(Contract):
    engine_version: str
    world_version: int
    snapshot_hash: str
    distance_measure: Literal["footprint", "centroid"] | None = None


class QueryResult(Contract):
    query: SpatialQuery  # the exact query that was executed
    items: list[ResultItem]
    geometry: QueryGeometry = QueryGeometry()
    excluded: list[Exclusion] = []
    warnings: list[str] = []
    method: QueryMethod


class AiQueryRequest(Contract):
    question: str = Field(min_length=3, max_length=1000)
    # Also ask the model to phrase the explanation. The model's text is shown only if it passes
    # the grounding check; otherwise the engine summary is returned.
    explain: bool = False


# Derived on the server from the executed query_type, never taken from model output.
AiIntent = Literal[
    "radius_search",
    "nearest",
    "distance",
    "zone_containment",
    "intersection",
    "route",
    "obstacles_on_route",
    "clarification",
    "unsupported",
]


class AiQueryResponse(Contract):
    """Result of POST /worlds/{id}/ai-query. `result` (from the spatial engine) is the source of
    truth; every other text field is derived from it or labelled as interpretation."""

    query_id: UUID
    world_id: UUID
    question: str
    status: Literal["ok", "needs_clarification", "unsupported"]
    intent: AiIntent
    query: SpatialQuery | None = None  # the validated query that was executed
    result: QueryResult | None = None
    matched_entity_ids: list[UUID] = []  # entities in `result.items`, for highlighting
    evidence: list[str] = []  # how the engine computed the result
    explanation: str  # always present; see explanation_source
    # engine_summary: written by code from `result`. model_checked: written by the model and
    # accepted because every name and number in it appears in `result`.
    explanation_source: Literal["engine_summary", "model_checked"] = "engine_summary"
    assumptions: list[str] = []
    warnings: list[str] = []
    clarification: str | None = None  # set when status == needs_clarification
    candidates: list[Candidate] = []  # objects the question may have meant
    reason: str | None = None  # set when status == unsupported
    model: str | None = None  # "<provider>:<model>" that interpreted the question
