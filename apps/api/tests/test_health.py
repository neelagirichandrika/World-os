from fastapi.testclient import TestClient
from worldos_api.config import Settings
from worldos_api.main import create_app


def test_health(client: TestClient):
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "env": "local", "ai": "not_configured"}
    assert r.headers["x-api-version"] == "1"


def test_default_app_imports_without_credentials():
    # `uvicorn worldos_api.main:app` must start with no environment configured.
    from worldos_api.main import app

    assert app.title == "WORLDOS API"


def test_cognito_mode_is_refused_not_faked():
    app = create_app(Settings(env="local", auth_mode="cognito", _env_file=None))  # type: ignore[call-arg]
    with TestClient(app) as c:
        assert c.get("/api/v1/health").status_code == 200
        # Unconfigured Cognito refuses (503) instead of letting requests through.
        r = c.get("/api/v1/worlds")
        assert r.status_code == 503 and r.json()["code"] == "auth_not_configured"
