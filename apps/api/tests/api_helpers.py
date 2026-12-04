import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[3]
FACTORY_JSON = ROOT / "tests" / "fixtures" / "factory" / "factory_demo.json"
P = "/api/v1"


def factory_data() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(FACTORY_JSON.read_text(encoding="utf-8"))
    return data


def entity_body(e: dict[str, Any]) -> dict[str, Any]:
    """Fixture entity -> EntityCreate body (server assigns id, source and confidence)."""
    body = {
        k: e[k]
        for k in (
            "name",
            "entity_type",
            "position",
            "rotation",
            "bounding_box",
            "is_obstacle",
            "metadata",
        )
    }
    if e.get("footprint") is not None:
        body["footprint"] = e["footprint"]
    return body


def zone_body(z: dict[str, Any]) -> dict[str, Any]:
    return {k: z[k] for k in ("name", "kind", "footprint", "y_min", "y_max", "metadata")}


def load_factory(client: TestClient, headers: dict[str, str] | None = None) -> str:
    """Create the synthetic factory through the public API. Returns the world id."""
    data = factory_data()
    r = client.post(f"{P}/worlds", json={"name": data["world"]["name"]}, headers=headers)
    assert r.status_code == 201, r.text
    world_id: str = r.json()["id"]
    for z in data["zones"]:
        assert (
            client.post(
                f"{P}/worlds/{world_id}/zones", json=zone_body(z), headers=headers
            ).status_code
            == 201
        )
    for e in data["entities"]:
        resp = client.post(f"{P}/worlds/{world_id}/entities", json=entity_body(e), headers=headers)
        assert resp.status_code == 201, resp.text
    return world_id
