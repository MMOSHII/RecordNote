from __future__ import annotations

import json
from pathlib import Path

from app.core.config import AppSettings, RuntimeConfigService
from app.services.manifest_service import ManifestService
from app.services.share_repository import ShareRepository
from app.services.share_service import ShareService


def _prepare_job(tmp_path: Path) -> RuntimeConfigService:
    base_dir = tmp_path / "Data"
    job_dir = base_dir / "user_a" / "job_1"
    job_dir.mkdir(parents=True, exist_ok=True)
    manifest = {
        "folder_name": "job_1",
        "file_name": "meeting",
        "created_at": "2026-01-01T00:00:00+00:00",
        "updated_at": "2026-01-01T00:00:00+00:00",
        "status": {"transcribe": "done"},
        "files": {
            "transcript_txt": "meeting.txt",
            "summary_txt": "meeting_final_summary.txt",
            "flashcards_json": "meeting_flashcards.json",
        },
    }
    with (job_dir / "manifest.json").open("w", encoding="utf-8") as handle:
        json.dump(manifest, handle)
    (job_dir / "meeting.txt").write_text("hello transcript", encoding="utf-8")
    (job_dir / "meeting_final_summary.txt").write_text("hello summary", encoding="utf-8")
    (job_dir / "meeting_flashcards.json").write_text('[{"front":"Q","back":"A"}]', encoding="utf-8")
    return RuntimeConfigService(
        AppSettings(
            base_dir=str(base_dir),
            share_url_secret="test-secret",
            share_default_expiry_hours=24,
            config_store_path=str(tmp_path / "runtime_config.json"),
        )
    )


def test_share_create_get_revoke_flow(tmp_path: Path):
    config = _prepare_job(tmp_path)
    repo = ShareRepository(config_service=config, manifest_service=ManifestService())
    service = ShareService(config_service=config, share_repository=repo)

    created = service.create_share(
        user_id="user_a",
        folder_name="job_1",
        expires_in_hours=12,
        base_public_url="http://localhost:8000/#/share",
    )
    assert created["share_id"]
    assert "token=" in created["public_url"]
    assert "sig=" in created["public_url"]

    share_id = created["share_id"]
    token = created["public_url"].split("token=", 1)[1].split("&", 1)[0]
    sig = created["public_url"].split("sig=", 1)[1]
    shared = service.get_public_share(share_id=share_id, token=token, sig=sig)
    assert shared["metadata"]["folder_name"] == "job_1"
    assert shared["transcript"] == "hello transcript"
    assert shared["summary"] == "hello summary"
    assert len(shared["flashcards"]) == 1

    revoked = service.revoke_share(user_id="user_a", share_id=share_id)
    assert revoked["revoked"] is True

