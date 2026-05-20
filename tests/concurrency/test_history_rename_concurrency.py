from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app.core.config import AppSettings, RuntimeConfigService
from app.services.history_service import HistoryService
from app.services.manifest_service import ManifestService


def _seed_job(base_dir: Path) -> None:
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


def test_history_rename_concurrency(tmp_path: Path):
    base_dir = tmp_path / "Data"
    _seed_job(base_dir)
    cfg = RuntimeConfigService(
        AppSettings(
            base_dir=str(base_dir),
            config_store_path=str(tmp_path / "runtime_config.json"),
        )
    )
    service = HistoryService(config_service=cfg, manifest_service=ManifestService())
    titles = [f"Meeting Title {idx}" for idx in range(10)]

    with ThreadPoolExecutor(max_workers=5) as executor:
        list(
            executor.map(
                lambda title: service.rename_history(user_id="user_a", history_id="job_1", title=title),
                titles,
            )
        )

    final_manifest = ManifestService().read(str(base_dir / "user_a" / "job_1"))
    assert final_manifest["title"] in set(titles)
    assert final_manifest["metadata"]["original_folder_name"] == "job_1"
