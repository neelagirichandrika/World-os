import os
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tests"))  # fake_llm.py (tests only)

from worldos_api.config import Settings  # noqa: E402
from worldos_api.main import create_app  # noqa: E402
from worldos_api.sqlite_repository import SqliteRepository  # noqa: E402


@pytest.fixture(autouse=True)
def _hermetic_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests must not depend on the developer's WORLDOS_* variables (storage, LLM, auth...)."""
    for name in [n for n in os.environ if n.startswith("WORLDOS_")]:
        monkeypatch.delenv(name)


@pytest.fixture(params=["memory", "sqlite"])
def app(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[FastAPI]:
    """Every API test runs against both repositories."""
    repo = SqliteRepository(str(tmp_path / "worldos.db")) if request.param == "sqlite" else None
    yield create_app(
        Settings(env="local", auth_mode="dev", _env_file=None),  # type: ignore[call-arg]
        repository=repo,
    )
    if isinstance(repo, SqliteRepository):
        repo.close()


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as c:
        yield c
