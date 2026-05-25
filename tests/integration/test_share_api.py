from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.dependencies import get_auth_service, get_share_service
from app.api.routes.share_routes import router
from app.core.config import AppSettings, RuntimeConfigService
from app.services.manifest_service import ManifestService
from app.services.share_repository import ShareRepository
from app.services.share_service import ShareService


class _AuthStub:
    def resolve_user(self, token: str) -> str:
        if token == "token-ok":
            return "user_a"
        if token == "token-b":
            return "user_b"
        raise ValueError("bad token")

    def resolve_user_from_auth(self, google_token=None, authorization=None) -> str:
        if google_token == "token-ok":
            return "user_a"
        if google_token == "token-b":
            return "user_b"
        if authorization == "Bearer token-ok":
            return "user_a"
        if authorization == "Bearer token-b":
            return "user_b"
        raise ValueError("bad token")


def _make_app(tmp_path: Path) -> FastAPI:
    base_dir = tmp_path / "Data"
    job_dir = base_dir / "user_a" / "job_1"
    job_dir.mkdir(parents=True, exist_ok=True)
    with (job_dir / "manifest.json").open("w", encoding="utf-8") as handle:
        json.dump(
            {
                "folder_name": "job_1",
                "file_name": "meeting",
                "created_at": "2026-01-01T00:00:00+00:00",
                "updated_at": "2026-01-01T00:00:00+00:00",
                "status": {"transcribe": "done"},
                "files": {"transcript_txt": "meeting.txt", "summary_txt": "meeting_final_summary.txt"},
            },
            handle,
        )
    (job_dir / "meeting.txt").write_text("hello transcript", encoding="utf-8")
    (job_dir / "meeting_final_summary.txt").write_text("hello summary", encoding="utf-8")

    cfg = RuntimeConfigService(
        AppSettings(
            base_dir=str(base_dir),
            share_url_secret="test-secret",
            config_store_path=str(tmp_path / "runtime_config.json"),
        )
    )
    share_service = ShareService(
        config_service=cfg,
        share_repository=ShareRepository(config_service=cfg, manifest_service=ManifestService()),
    )
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_auth_service] = lambda: _AuthStub()
    app.dependency_overrides[get_share_service] = lambda: share_service
    return app


def test_share_create_get_delete(tmp_path: Path):
    client = TestClient(_make_app(tmp_path))

    create_resp = client.post(
        "/api/v1/share/create",
        json={"folder_name": "job_1", "expires_in_hours": 2},
        headers={"Authorization": "Bearer token-ok"},
    )
    assert create_resp.status_code == 200
    created = create_resp.json()
    share_id = created["share_id"]
    token = created["public_url"].split("token=", 1)[1].split("&", 1)[0]
    sig = created["public_url"].split("sig=", 1)[1]

    read_resp = client.get(f"/api/v1/share/{share_id}", params={"token": token, "sig": sig})
    assert read_resp.status_code == 200
    payload = read_resp.json()
    assert payload["metadata"]["folder_name"] == "job_1"
    assert payload["summary"] == "hello summary"

    rename_resp = client.patch(
        f"/api/v1/share/{share_id}/rename",
        headers={"Authorization": "Bearer token-ok"},
        json={"title": "Shared Meeting Notes"},
    )
    assert rename_resp.status_code == 200
    assert rename_resp.json()["title"] == "Shared Meeting Notes"

    read_renamed = client.get(f"/api/v1/share/{share_id}", params={"token": token, "sig": sig})
    assert read_renamed.status_code == 200
    assert read_renamed.json()["metadata"]["title"] == "Shared Meeting Notes"

    unauthorized_rename = client.patch(
        f"/api/v1/share/{share_id}/rename",
        headers={"Authorization": "Bearer token-b"},
        json={"title": "Should Fail"},
    )
    assert unauthorized_rename.status_code == 404

    delete_resp = client.delete(f"/api/v1/share/{share_id}", headers={"Authorization": "Bearer token-ok"})
    assert delete_resp.status_code == 200
    assert delete_resp.json()["revoked"] is True
