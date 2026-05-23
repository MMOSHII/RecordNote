from __future__ import annotations

import json
from pathlib import Path

from app.core.config import AppSettings, RuntimeConfigService
from app.services.history_service import HistoryService
from app.services.manifest_service import ManifestService


def _make_service(tmp_path: Path) -> HistoryService:
    return HistoryService(
        config_service=RuntimeConfigService(
            AppSettings(base_dir=str(tmp_path / "Data"), config_store_path=str(tmp_path / "runtime_config.json"))
        ),
        manifest_service=ManifestService(),
    )


def test_list_history_returns_dashboard_summary(tmp_path: Path):
    base_dir = tmp_path / "Data" / "user_a"
    base_dir.mkdir(parents=True, exist_ok=True)

    fixtures = [
        ("job_03", {"visualize": "pending"}),
        ("job_02", {"summarize": "done"}),
        ("job_01", {"transcribe": "done"}),
    ]
    for folder_name, status in fixtures:
        job_dir = base_dir / folder_name
        job_dir.mkdir(parents=True, exist_ok=True)
        with (job_dir / "manifest.json").open("w", encoding="utf-8") as handle:
            json.dump(
                {
                    "folder_name": folder_name,
                    "file_name": "meeting",
                    "status": status,
                },
                handle,
            )

    payload = _make_service(tmp_path).list_history(user_id="user_a", page=1, page_size=2)

    assert [job["folder_name"] for job in payload["jobs"]] == ["job_03", "job_02"]
    assert payload["summary"] == {
        "total_jobs": 3,
        "completed_jobs": 2,
        "pending_jobs": 1,
        "recent_jobs": [
            {"folder_name": "job_03", "file_name": "meeting", "status": {"visualize": "pending"}, "display_title": "meeting"},
            {"folder_name": "job_02", "file_name": "meeting", "status": {"summarize": "done"}, "display_title": "meeting"},
            {"folder_name": "job_01", "file_name": "meeting", "status": {"transcribe": "done"}, "display_title": "meeting"},
        ],
    }
