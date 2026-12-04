"""What the model is allowed to know about a world: a capped list of objects with short aliases.

Names come from users and imported assets, so they are untrusted. They are cleaned (control
characters removed, whitespace collapsed, length capped) and only ever placed in a JSON data
block of the prompt. The model refers to objects by alias (e1, z1); aliases are mapped back to
real ids here, so an id the model invents or copies from injected text cannot match anything.
"""

import json
import unicodedata
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from worldos_contracts import SpatialEntity, Zone

MAX_NAME_CHARS = 80
DEFAULT_MAX_ENTITIES = 400


def clean_text(text: str, limit: int = MAX_NAME_CHARS) -> str:
    kept = "".join(" " if unicodedata.category(ch).startswith("C") else ch for ch in text)
    collapsed = " ".join(kept.split())
    return collapsed if len(collapsed) <= limit else collapsed[: limit - 1] + "…"


@dataclass(frozen=True)
class CatalogEntry:
    alias: str
    id: UUID
    name: str  # cleaned
    kind: Literal["entity", "zone"]
    type: str  # entity_type or zone kind


@dataclass(frozen=True)
class WorldCatalog:
    world_id: UUID
    entities: tuple[CatalogEntry, ...]
    zones: tuple[CatalogEntry, ...]
    entity_types: tuple[tuple[str, int], ...]  # every type in the world with its count
    total_entities: int

    @classmethod
    def build(
        cls,
        world_id: UUID,
        entities: Sequence[SpatialEntity],
        zones: Sequence[Zone],
        *,
        max_entities: int = DEFAULT_MAX_ENTITIES,
    ) -> "WorldCatalog":
        foreign = [e.id for e in entities if e.world_id != world_id]
        foreign += [z.id for z in zones if z.world_id != world_id]
        if foreign:
            raise ValueError("catalog objects must belong to the catalog's world")
        ordered = sorted(entities, key=lambda e: (e.entity_type, e.name.casefold(), str(e.id)))
        ents = tuple(
            CatalogEntry(f"e{i + 1}", e.id, clean_text(e.name), "entity", e.entity_type)
            for i, e in enumerate(ordered[:max_entities])
        )
        zns = tuple(
            CatalogEntry(f"z{i + 1}", z.id, clean_text(z.name), "zone", z.kind)
            for i, z in enumerate(sorted(zones, key=lambda z: (z.name.casefold(), str(z.id))))
        )
        counts = Counter(e.entity_type for e in entities)
        return cls(
            world_id=world_id,
            entities=ents,
            zones=zns,
            entity_types=tuple(sorted(counts.items())),
            total_entities=len(entities),
        )

    @property
    def type_names(self) -> frozenset[str]:
        return frozenset(t for t, _ in self.entity_types)

    @property
    def truncated(self) -> bool:
        return self.total_entities > len(self.entities)

    def by_alias(self, alias: str) -> CatalogEntry | None:
        for entry in (*self.entities, *self.zones):
            if entry.alias == alias:
                return entry
        return None

    def name_of(self, object_id: UUID) -> str | None:
        for entry in (*self.entities, *self.zones):
            if entry.id == object_id:
                return entry.name
        return None

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(e.name for e in (*self.entities, *self.zones))

    def prompt_json(self) -> str:
        data = {
            "objects": [{"ref": e.alias, "name": e.name, "type": e.type} for e in self.entities],
            "zones": [{"ref": z.alias, "name": z.name, "kind": z.type} for z in self.zones],
            "entity_types": [t for t, _ in self.entity_types],
        }
        if self.truncated:
            data["note"] = (
                f"{len(self.entities)} of {self.total_entities} objects listed; "
                "use entity_type refs for the rest"
            )
        return json.dumps(data, ensure_ascii=False, separators=(",", ":"))
