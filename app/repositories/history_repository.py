from __future__ import annotations

from typing import Any, Dict

from app.core.config import RuntimeConfigService
from app.services.manifest_service import ManifestService
from app.utils.path_utils import safe_join, sanitize_name


class HistoryRepository:
    def __init__(self, *, config_service: RuntimeConfigService, manifest_service: ManifestService) -> None:
        self._config_service = config_service
        self._manifest_service = manifest_service

    def job_dir(self, *, user_id: str, history_id: str) -> str:
        return safe_join(self._config_service.snapshot().base_dir, sanitize_name(user_id, "user_id"), sanitize_name(history_id, "history_id"))

    def read_manifest(self, *, user_id: str, history_id: str) -> Dict[str, Any]:
        return self._manifest_service.read(self.job_dir(user_id=user_id, history_id=history_id))

    def write_manifest(self, *, user_id: str, history_id: str, manifest: Dict[str, Any]) -> None:
        self._manifest_service.write(self.job_dir(user_id=user_id, history_id=history_id), manifest)
