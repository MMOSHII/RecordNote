from __future__ import annotations

import io
from pathlib import Path

from app.core.config import AppSettings, RuntimeConfigService
from app.services.manifest_service import ManifestService
from app.services.upload_service import UploadService


def _make_service(tmp_path: Path) -> UploadService:
    config = RuntimeConfigService(
        AppSettings(
            base_dir=str(tmp_path / "Data"),
            config_store_path=str(tmp_path / "runtime_config.json"),
        )
    )
    return UploadService(config, manifest_service=ManifestService())


def test_upload_init_creates_manifest_immediately(tmp_path: Path):
    service = _make_service(tmp_path)
    result = service.init_session(
        user_id="u1",
        filename="meeting.wav",
        total_chunks=3,
        file_size=1024,
        transcribe_lang="en",
    )
    assert result["upload_id"].startswith("up_")
    assert result["folder_name"]

    manifest_path = tmp_path / "Data" / "u1" / result["folder_name"] / "manifest.json"
    assert manifest_path.exists()

    manifest = ManifestService().read(str(manifest_path.parent))
    assert manifest["status"]["transcribe"] == "uploading"
    assert manifest["upload_session"]["total_chunks"] == 3
    assert manifest["upload_session"]["received_chunks"] == []


def test_upload_chunk_updates_manifest_progress(tmp_path: Path):
    service = _make_service(tmp_path)
    init = service.init_session(
        user_id="u1",
        filename="clip.wav",
        total_chunks=2,
        file_size=20,
        transcribe_lang=None,
    )
    upload_id = init["upload_id"]
    folder_name = init["folder_name"]

    service.save_chunk(
        user_id="u1",
        upload_id=upload_id,
        chunk_index=0,
        chunk_file=io.BytesIO(b"chunk-0"),
    )
    service.save_chunk(
        user_id="u1",
        upload_id=upload_id,
        chunk_index=1,
        chunk_file=io.BytesIO(b"chunk-1"),
    )

    manifest = ManifestService().read(str(tmp_path / "Data" / "u1" / folder_name))
    assert manifest["upload_session"]["received_chunks"] == [0, 1]
    assert manifest["status"]["transcribe"] == "processing"
