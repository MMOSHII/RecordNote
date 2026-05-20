from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient

from app.api.config import router
from app.core.config import AppSettings, RuntimeConfigService
from app.core.dependencies import get_config_service


def _make_test_app(tmp_path: Path, token: str = "secret-token") -> tuple[FastAPI, RuntimeConfigService]:
    service = RuntimeConfigService(
        AppSettings(config_store_path=str(tmp_path / "runtime_config.json"), config_admin_token=token)
    )
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_config_service] = lambda: service
    return app, service


def test_config_api_requires_token(tmp_path: Path):
    app, _ = _make_test_app(tmp_path)
    client = TestClient(app)

    response = client.get("/api/v1/config")
    assert response.status_code == 401


def test_config_api_update(tmp_path: Path):
    app, _ = _make_test_app(tmp_path)
    client = TestClient(app)

    response = client.put(
        "/api/v1/config",
        headers={"X-Config-Token": "secret-token"},
        json={"patch": {"rate_limit_requests_per_minute": 250}},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["config"]["rate_limit_requests_per_minute"] == 250


@pytest.mark.asyncio
async def test_config_api_reload(tmp_path: Path):
    app, service = _make_test_app(tmp_path)
    service.update({"log_level": "DEBUG"})

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/api/v1/config/reload",
            headers={"Authorization": "Bearer secret-token"},
        )

    assert response.status_code == 200
    assert response.json()["config"]["log_level"] == "DEBUG"


@pytest.mark.asyncio
async def test_config_api_reset(tmp_path: Path):
    app, service = _make_test_app(tmp_path)
    service.update({"rate_limit_requests_per_minute": 333})

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/api/v1/config/reset",
            headers={"Authorization": "Bearer secret-token"},
        )

    assert response.status_code == 200
    assert response.json()["config"]["rate_limit_requests_per_minute"] == 120
