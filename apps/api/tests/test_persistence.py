"""World rename/delete (both repositories) and SQLite persistence across an API restart."""

from pathlib import Path
from uuid import uuid4

from api_helpers import P, load_factory
from fastapi.testclient import TestClient
from worldos_api.config import Settings
from worldos_api.main import create_app
from worldos_api.sqlite_repository import SqliteRepository
from worldos_contracts import Simulation, World

BLOCK_PATH = {"kind": "block_zone", "zone": {"kind": "zone_name", "value": "Main Pathway"}}


def test_rename_world(client: TestClient) -> None:
    wid = client.post(f"{P}/worlds", json={"name": "Old"}).json()["id"]
    r = client.patch(f"{P}/worlds/{wid}", json={"name": "New name"})
    assert r.status_code == 200 and World.model_validate(r.json()).name == "New name"
    assert client.get(f"{P}/worlds/{wid}").json()["name"] == "New name"


def test_rename_validation_and_unknown_fields(client: TestClient) -> None:
    wid = client.post(f"{P}/worlds", json={"name": "W"}).json()["id"]
    assert client.patch(f"{P}/worlds/{wid}", json={"name": ""}).status_code == 422
    r = client.patch(f"{P}/worlds/{wid}", json={"name": "ok", "status": "failed"})
    assert r.status_code == 422 and r.json()["code"] == "validation_failed"


def test_delete_world_removes_everything(client: TestClient) -> None:
    wid = load_factory(client)
    assert (
        client.post(
            f"{P}/worlds/{wid}/simulations", json={"modifications": [BLOCK_PATH]}
        ).status_code
        == 201
    )
    assert client.delete(f"{P}/worlds/{wid}").status_code == 204
    for url in (
        f"{P}/worlds/{wid}",
        f"{P}/worlds/{wid}/entities",
        f"{P}/worlds/{wid}/zones",
        f"{P}/worlds/{wid}/simulations",
    ):
        r = client.get(url)
        assert r.status_code == 404 and r.json()["code"] == "not_found"
    assert client.delete(f"{P}/worlds/{wid}").status_code == 404
    assert client.get(f"{P}/worlds").json()["items"] == []


def test_delete_and_rename_respect_ownership(client: TestClient) -> None:
    wid = client.post(f"{P}/worlds", json={"name": "A"}, headers={"X-Dev-User": "alice"}).json()[
        "id"
    ]
    bob = {"X-Dev-User": "bob"}
    assert client.delete(f"{P}/worlds/{wid}", headers=bob).status_code == 404
    assert client.patch(f"{P}/worlds/{wid}", json={"name": "x"}, headers=bob).status_code == 404
    assert client.get(f"{P}/worlds/{wid}", headers={"X-Dev-User": "alice"}).status_code == 200
    assert client.delete(f"{P}/worlds/{uuid4()}").status_code == 404


def test_sqlite_data_survives_restart(tmp_path: Path) -> None:
    db = str(tmp_path / "restart.db")
    settings = Settings(env="local", auth_mode="dev", _env_file=None)  # type: ignore[call-arg]

    repo1 = SqliteRepository(db)
    with TestClient(create_app(settings, repository=repo1)) as c1:
        wid = load_factory(c1)
        sim = Simulation.model_validate(
            c1.post(f"{P}/worlds/{wid}/simulations", json={"modifications": [BLOCK_PATH]}).json()
        )
        world_before = c1.get(f"{P}/worlds/{wid}").json()
        entities_before = c1.get(f"{P}/worlds/{wid}/entities?limit=200").json()
        query = {
            "query_type": "find_within_distance",
            "target_entity": {"kind": "entity_type", "value": "machine"},
            "spatial_constraints": [
                {
                    "kind": "within_distance",
                    "of": {"kind": "entity_name", "value": "Emergency Exit"},
                    "distance_m": 5,
                }
            ],
        }
        result_before = c1.post(f"{P}/worlds/{wid}/queries", json=query).json()
    repo1.close()

    repo2 = SqliteRepository(db)  # a new process would open the same file
    with TestClient(create_app(settings, repository=repo2)) as c2:
        assert c2.get(f"{P}/worlds/{wid}").json() == world_before
        assert c2.get(f"{P}/worlds/{wid}/entities?limit=200").json() == entities_before
        assert c2.post(f"{P}/worlds/{wid}/queries", json=query).json() == result_before
        again = Simulation.model_validate(
            c2.get(f"{P}/worlds/{wid}/simulations/{sim.scenario_id}").json()
        )
        assert again == sim
        assert len(c2.get(f"{P}/worlds/{wid}/zones").json()["items"]) == 3
    repo2.close()


def test_settings_select_sqlite_backend(tmp_path: Path) -> None:
    db = tmp_path / "sub" / "worldos.db"
    settings = Settings(  # type: ignore[call-arg]
        env="local",
        auth_mode="dev",
        storage_backend="sqlite",
        sqlite_path=str(db),
        _env_file=None,  # pyright: ignore[reportCallIssue]
    )
    with TestClient(create_app(settings)) as c:
        assert c.post(f"{P}/worlds", json={"name": "persisted"}).status_code == 201
    assert db.exists()
