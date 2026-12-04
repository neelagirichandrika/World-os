"""Typed errors. The API maps each to a problem+json code (see docs/API_CONTRACT.md).

The engine never returns a guess when it cannot compute an answer; it raises one of these.
"""

from collections.abc import Sequence
from uuid import UUID

from worldos_contracts import Candidate


class SpatialError(Exception):
    """Base class for every error raised deliberately by the engine."""

    code = "spatial_error"


class InvalidGeometry(SpatialError):
    """A coordinate, bounding box, footprint or zone polygon cannot be used."""

    code = "invalid_geometry"


class MissingGeometry(SpatialError):
    """An operation needs geometry that an entity does not have."""

    code = "missing_geometry"

    def __init__(self, message: str, *, entity_id: UUID | None = None) -> None:
        super().__init__(message)
        self.entity_id = entity_id


class InvalidRadius(SpatialError, ValueError):
    code = "invalid_radius"


class DuplicateEntityId(SpatialError):
    code = "duplicate_entity_id"


class WorldMismatch(SpatialError):
    """Objects from different worlds were mixed. Each world has its own coordinate frame, so
    distances between them are meaningless."""

    code = "world_mismatch"


class LimitExceeded(SpatialError):
    code = "limit_exceeded"


class InvalidQuery(SpatialError):
    """The query is well formed but semantically unusable (for example a zone used as target)."""

    code = "invalid_query"


class UnsupportedQueryType(SpatialError):
    code = "not_implemented"


class ReferenceNotFound(SpatialError):
    code = "reference_not_found"

    def __init__(self, kind: str, value: str) -> None:
        super().__init__(f"no {kind} matches {value!r}")
        self.kind = kind
        self.value = value


class AmbiguousReference(SpatialError):
    code = "ambiguous_reference"

    def __init__(self, kind: str, value: str, candidates: Sequence[Candidate]) -> None:
        super().__init__(f"{kind} {value!r} matches {len(candidates)} objects")
        self.kind = kind
        self.value = value
        self.candidates = tuple(candidates)
