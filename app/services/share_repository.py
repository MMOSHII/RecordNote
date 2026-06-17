from __future__ import annotations

import base64
import json
import os
from typing import Any, Dict, Optional

from fastapi import HTTPException

from app.core.config import RuntimeConfigService
from app.services.manifest_service import ManifestService
from app.utils.path_utils import safe_join, sanitize_name


class ShareRepository:
    def __init__(self, *, config_service: RuntimeConfigService, manifest_service: ManifestService) -> None:
        self._config_service = config_service
        self._manifest_service = manifest_service

    def _share_root(self) -> str:
        root = safe_join(self._config_service.snapshot().base_dir, "_shares")
        os.makedirs(root, exist_ok=True)
        return root

    def _share_path(self, share_id: str) -> str:
        return safe_join(self._share_root(), f"{sanitize_name(share_id, 'share_id')}.json")

    def read_share(self, share_id: str) -> Dict[str, Any]:
        path = self._share_path(share_id)
        if not os.path.exists(path):
            raise HTTPException(status_code=404, detail="Share not found.")
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)

    def save_share(self, payload: Dict[str, Any]) -> None:
        share_id = payload.get("share_id")
        if not isinstance(share_id, str) or not share_id.strip():
            raise HTTPException(status_code=400, detail="Invalid share payload.")
        with open(self._share_path(share_id), "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)

    def read_job_snapshot(self, *, user_id: str, folder_name: str) -> Dict[str, Any]:
        job_dir = safe_join(self._config_service.snapshot().base_dir, sanitize_name(user_id, "user_id"), sanitize_name(folder_name, "folder_name"))
        manifest = self._manifest_service.read(job_dir)
        files = manifest.get("files", {})

        def read_text(key: str) -> str:
            file_name = files.get(key)
            if not file_name:
                return ""
            path = safe_join(job_dir, sanitize_name(file_name, key))
            if not os.path.exists(path):
                return ""
            with open(path, "r", encoding="utf-8") as handle:
                return handle.read()

        def read_json_list(key: str) -> list[dict[str, Any]]:
            file_name = files.get(key)
            if not file_name:
                return []
            path = safe_join(job_dir, sanitize_name(file_name, key))
            if not os.path.exists(path):
                return []
            with open(path, "r", encoding="utf-8") as handle:
                payload = json.load(handle)
            return payload if isinstance(payload, list) else []

        visualization: Optional[str] = None
        image_file = files.get("timeline_png")
        if image_file:
            image_path = safe_join(job_dir, sanitize_name(image_file, "timeline_png"))
            if os.path.exists(image_path):
                with open(image_path, "rb") as handle:
                    encoded = base64.b64encode(handle.read()).decode("ascii")
                visualization = f"data:image/png;base64,{encoded}"

        return {
            "metadata": {
                "folder_name": manifest.get("folder_name"),
                "file_name": manifest.get("file_name"),
                "title": manifest.get("title") or manifest.get("display_title") or manifest.get("file_name") or manifest.get("folder_name"),
                "created_at": manifest.get("created_at"),
                "updated_at": manifest.get("updated_at"),
                "status": manifest.get("status"),
                "provider": manifest.get("provider"),
                "model": manifest.get("model"),
            },
            "transcript": read_text("transcript_txt"),
            "summary": read_text("summary_txt"),
            "visualization": visualization,
            "flashcards": read_json_list("flashcards_json"),
        }
