from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes.stt_provider_routes import router
from app.core.config import AppSettings, RuntimeConfigService
from app.core.dependencies import get_config_service


def _make_test_app(tmp_path: Path, token: str = "secret-token"):
    service = RuntimeConfigService(
        AppSettings(
            config_store_path=str(tmp_path / "runtime_config.json"),
            config_admin_token=token,
            stt_providers={
                "faster_whisper": {"enabled": True, "model": "medium", "timeout_seconds": 300, "concurrency_limit": 1}
            },
        )
    )
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_config_service] = lambda: service
    return app


def test_stt_provider_config_requires_token(tmp_path: Path):
    app = _make_test_app(tmp_path)
    client = TestClient(app)

    response = client.get("/api/v1/stt/providers/config")
    assert response.status_code == 401


def test_stt_provider_config_get_and_update(tmp_path: Path):
    app = _make_test_app(tmp_path)
    client = TestClient(app)

    get_response = client.get("/api/v1/stt/providers/config", headers={"X-Config-Token": "secret-token"})
    assert get_response.status_code == 200
    assert get_response.json()["active_provider"] == "faster_whisper"

    update_response = client.put(
        "/api/v1/stt/providers/config",
        headers={"X-Config-Token": "secret-token"},
        json={
            "active_provider": "openai",
            "providers": {
                "openai": {
                    "enabled": True,
                    "model": "gpt-4o-mini-transcribe",
                    "api_key": "super-secret",
                    "api_key_env": "OPENAI_API_KEY",
                    "timeout_seconds": 120,
                    "concurrency_limit": 2,
                }
            },
        },
    )
    assert update_response.status_code == 200
    body = update_response.json()
    assert body["active_provider"] == "openai"
    assert body["providers"]["openai"]["api_key_configured"] is True
