"""GET /worlds/{id}/versions: the change log."""

from api_helpers import P, load_factory
from fastapi.testclient import TestClient
from worldos_contracts import Page, WorldChange

BLOCK = {"kind": "block_zone", "zone": {"kind": "zone_name", "value": "Main Pathway"}}


def changes(client: TestClient, wid: str, **params: object) -> Page[WorldChange]:
    r = client.get(f"{P}/worlds/{wid}/versions", params=params)
    assert r.status_code == 200, r.text
    return Page[WorldChange].model_validate(r.json())


def test_history_records_every_change_newest_first(client: TestClient) -> None:
    wid = load_factory(client)
    client.patch(f"{P}/worlds/{wid}", json={"name": "Hall B"})
    client.post(f"{P}/worlds/{wid}/simulations", json={"modifications": [BLOCK]})
    items = changes(client, wid, limit=200).items
    kinds = [c.change for c in items]
    # 1 create + 3 zones + 11 entities + rename + simulation
    assert len(items) == 17
    assert kinds[0] == "simulated" and kinds[1] == "renamed" and kinds[-1] == "created"
    assert kinds.count("zone_added") == 3 and kinds.count("entity_added") == 11
    assert items[-1].world_version == 1
    assert items[1].detail == "Synthetic Factory (demo) -> Hall B"
    assert items[0].world_version == items[1].world_version == 15  # neither bumps the version
    assert all(c.user_sub == "dev-user" for c in items)
    entity_versions = [c.world_version for c in items if c.change == "entity_added"]
    assert entity_versions == sorted(entity_versions, reverse=True)


def test_history_paginates(client: TestClient) -> None:
    wid = load_factory(client)
    first = changes(client, wid, limit=5)
    assert len(first.items) == 5 and first.next_cursor
    rest = changes(client, wid, limit=200, cursor=first.next_cursor)
    assert len(first.items) + len(rest.items) == 15 and rest.next_cursor is None
    # newest first across the page boundary: the second page starts at or below the first's end
    assert first.items[-1].world_version >= rest.items[0].world_version


def test_history_follows_access_rules(client: TestClient) -> None:
    owner = {"X-Dev-User": "olivia"}
    wid = client.post(f"{P}/worlds", json={"name": "W"}, headers=owner).json()["id"]
    assert (
        client.get(f"{P}/worlds/{wid}/versions", headers={"X-Dev-User": "sam"}).status_code == 404
    )
    client.put(f"{P}/worlds/{wid}/members/vera", json={"role": "viewer"}, headers=owner)
    r = client.get(f"{P}/worlds/{wid}/versions", headers={"X-Dev-User": "vera"})
    assert r.status_code == 200 and r.json()["items"][0]["change"] == "created"


def test_deleting_the_world_removes_its_history(client: TestClient) -> None:
    wid = load_factory(client)
    assert client.delete(f"{P}/worlds/{wid}").status_code == 204
    assert client.get(f"{P}/worlds/{wid}/versions").status_code == 404
