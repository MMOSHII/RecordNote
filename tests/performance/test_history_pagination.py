from __future__ import annotations

import json
from pathlib import Path

from app.core.config import AppSettings, RuntimeConfigService
from app.services.history_service import HistoryService
from app.services.manifest_service import ManifestService


def test_history_pagination_returns_requested_page_size(tmp_path: Path):
    base_dir = Path(tmp_path) / "Data" / "user_a"
    base_dir.mkdir(parents=True, exist_ok=True)

    for i in range(35):
        job_dir = base_dir / f"job_{i:02d}"
        job_dir.mkdir(parents=True, exist_ok=True)
        with (job_dir / "manifest.json").open("w", encoding="utf-8") as handle:
            json.dump(
                {
                    "folder_name": f"job_{i:02d}",
                    "file_name": "meeting",
                    "status": {"transcribe": "done"},
                },
                handle,
            )

    service = HistoryService(
        config_service=RuntimeConfigService(
            AppSettings(base_dir=str(Path(tmp_path) / "Data"), config_store_path=str(Path(tmp_path) / "runtime_config.json"))
        ),
        manifest_service=ManifestService(),
    )

    page_1 = service.list_history(user_id="user_a", page=1, page_size=10)
    page_2 = service.list_history(user_id="user_a", page=2, page_size=10)
    page_4 = service.list_history(user_id="user_a", page=4, page_size=10)

    assert len(page_1["jobs"]) == 10
    assert len(page_2["jobs"]) == 10
    assert len(page_4["jobs"]) == 5
    assert page_1["pagination"]["total"] == 35
    assert page_4["pagination"]["has_next"] is False

