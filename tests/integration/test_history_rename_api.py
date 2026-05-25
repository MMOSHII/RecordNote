from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.dependencies import get_auth_service, get_history_service
from app.api.routes.history_routes import router
from app.core.config import AppSettings, RuntimeConfigService
from app.services.history_service import HistoryService
from app.services.manifest_service import ManifestService


class _AuthStub:
    def resolve_user(self, token: str) -> str:
        if token == "token-ok":
            return "user_a"
        if token == "token-b":
            return "user_b"
        raise ValueError("bad token")

    def resolve_user_from_auth(self, google_token=None, authorization=None) -> str:
        if google_token == "token-ok" or authorization == "Bearer token-ok":
            return "user_a"
        if google_token == "token-b" or authorization == "Bearer token-b":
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
                "file_name": "upload_2026_05_20_001",
                "created_at": "2026-01-01T00:00:00+00:00",
                "updated_at": "2026-01-01T00:00:00+00:00",
                "status": {"transcribe": "done"},
                "files": {"transcript_txt": "meeting.txt"},
            },
            handle,
        )
    (job_dir / "meeting.txt").write_text("hello transcript", encoding="utf-8")

    cfg = RuntimeConfigService(
        AppSettings(
            base_dir=str(base_dir),
            config_store_path=str(tmp_path / "runtime_config.json"),
        )
    )
    history_service = HistoryService(config_service=cfg, manifest_service=ManifestService())
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_auth_service] = lambda: _AuthStub()
    app.dependency_overrides[get_history_service] = lambda: history_service
    return app


def test_history_rename_updates_manifest_and_history_payload(tmp_path: Path):
    client = TestClient(_make_app(tmp_path))

    rename_resp = client.patch(
        "/api/v1/history/job_1/rename",
        headers={"Authorization": "Bearer token-ok"},
        json={"title": "Meeting With Client A"},
    )
    assert rename_resp.status_code == 200
    assert rename_resp.json()["title"] == "Meeting With Client A"

    history_resp = client.get("/api/v1/history", headers={"Authorization": "Bearer token-ok"})
    assert history_resp.status_code == 200
    jobs = history_resp.json()["jobs"]
    assert jobs[0]["title"] == "Meeting With Client A"
    assert jobs[0]["display_title"] == "Meeting With Client A"
    assert jobs[0]["metadata"]["original_folder_name"] == "job_1"
    assert jobs[0]["metadata"]["original_file_name"] == "upload_2026_05_20_001"


def test_history_rename_rejects_invalid_title(tmp_path: Path):
    client = TestClient(_make_app(tmp_path))

    rename_resp = client.patch(
        "/api/v1/history/job_1/rename",
        headers={"Authorization": "Bearer token-ok"},
        json={"title": "../bad/title"},
    )
    assert rename_resp.status_code == 400
    assert "invalid characters" in rename_resp.json()["detail"]


def test_history_rename_checks_ownership(tmp_path: Path):
    client = TestClient(_make_app(tmp_path))

    rename_resp = client.patch(
        "/api/v1/history/job_1/rename",
        headers={"Authorization": "Bearer token-b"},
        json={"title": "Cross User Rename"},
    )
    assert rename_resp.status_code == 404
