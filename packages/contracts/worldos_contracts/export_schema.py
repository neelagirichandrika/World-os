"""Write JSON Schema for every public contract to packages/contracts/schema/.

Run: uv run python -m worldos_contracts.export_schema [--check]
`--check` exits 1 if committed schema files differ from the models (used by CI and the
contracts-schema-sync hook). The web app generates TypeScript types from these files.
"""

import json
import sys
from pathlib import Path

from pydantic import BaseModel

from . import (
    AiQueryRequest,
    AiQueryResponse,
    AssetImportResult,
    EntityCreate,
    Member,
    MemberUpdate,
    Problem,
    QueryResult,
    SimulationRequest,
    SpatialEntity,
    SpatialQuery,
    SpatialRelationship,
    World,
    WorldChange,
    WorldCreate,
    WorldUpdate,
    Zone,
    ZoneCreate,
)
from .simulation import Simulation

MODELS: dict[str, type[BaseModel]] = {
    "World": World,
    "WorldCreate": WorldCreate,
    "WorldUpdate": WorldUpdate,
    "AssetImportResult": AssetImportResult,
    "WorldChange": WorldChange,
    "Member": Member,
    "MemberUpdate": MemberUpdate,
    "SpatialEntity": SpatialEntity,
    "EntityCreate": EntityCreate,
    "Zone": Zone,
    "ZoneCreate": ZoneCreate,
    "SpatialRelationship": SpatialRelationship,
    "SpatialQuery": SpatialQuery,
    "QueryResult": QueryResult,
    "AiQueryRequest": AiQueryRequest,
    "AiQueryResponse": AiQueryResponse,
    "Simulation": Simulation,
    "SimulationRequest": SimulationRequest,
    "Problem": Problem,
}
OUT = Path(__file__).resolve().parents[1] / "schema"


def _tupleize(node: object) -> object:
    """Pydantic emits fixed-length tuples as `prefixItems`, which json-schema-to-typescript
    reads as unknown. Rewrite homogeneous tuples to `items` + min/maxItems (equivalent for
    validation, and it generates `[number, number, number]`)."""
    if isinstance(node, dict):
        out = {k: _tupleize(v) for k, v in node.items()}
        prefix = out.get("prefixItems")
        if isinstance(prefix, list) and prefix and all(p == prefix[0] for p in prefix):
            del out["prefixItems"]
            out.pop("items", None)
            out["items"] = prefix[0]
            out["minItems"] = out["maxItems"] = len(prefix)
        return out
    if isinstance(node, list):
        return [_tupleize(v) for v in node]
    return node


def render() -> dict[str, str]:
    return {
        f"{name}.schema.json": json.dumps(
            _tupleize(model.model_json_schema()), indent=2, sort_keys=True
        )
        + "\n"
        for name, model in MODELS.items()
    }


def main() -> int:
    files = render()
    if "--check" in sys.argv:
        stale = [
            n for n, c in files.items() if not (OUT / n).exists() or (OUT / n).read_text() != c
        ]
        if stale:
            print("stale schema files:", ", ".join(stale))
            return 1
        return 0
    OUT.mkdir(exist_ok=True)
    for name, content in files.items():
        (OUT / name).write_text(content, newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
