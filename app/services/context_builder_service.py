from __future__ import annotations

import json
import os
from typing import Any, Dict, Optional

from app.core.config import RuntimeConfigService
from app.services.manifest_service import ManifestService
from app.utils.path_utils import safe_join, sanitize_name


class ContextBuilderService:
    def __init__(self, *, config_service: RuntimeConfigService, manifest_service: ManifestService) -> None:
        self._config_service = config_service
        self._manifest_service = manifest_service
        self._cache: dict[str, str] = {}

    @staticmethod
    def _read_text(path: str) -> str:
        if not os.path.exists(path):
            return ""
        with open(path, "r", encoding="utf-8") as handle:
            return handle.read()

    @staticmethod
    def _read_json(path: str) -> Any:
        if not os.path.exists(path):
            return None
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)

    @staticmethod
    def _trim(value: str, max_chars: int) -> str:
        if len(value) <= max_chars:
            return value
        return value[:max_chars] + "\n...[truncated for context window]"

    def build(
        self,
        *,
        user_id: str,
        history_id: str,
        context_window_chars: Optional[int] = None,
    ) -> Dict[str, Any]:
        settings = self._config_service.snapshot()
        max_chars = max(1000, int(context_window_chars or 12000))
        if settings.ollama_lightweight_mode:
            max_chars = min(max_chars, 6000)

        job_dir = safe_join(settings.base_dir, sanitize_name(user_id, "user_id"), sanitize_name(history_id, "history_id"))
        manifest = self._manifest_service.read(job_dir)
        updated_at = str(manifest.get("updated_at", ""))
        cache_key = f"{user_id}:{history_id}:{updated_at}:{max_chars}"
        if cache_key in self._cache:
            return {"context": self._cache[cache_key], "manifest": manifest, "job_dir": job_dir}

        files = manifest.get("files", {})
        transcript = self._read_text(safe_join(job_dir, sanitize_name(files.get("transcript_txt", ""), "transcript_txt"))) if files.get("transcript_txt") else ""
        summary = self._read_text(safe_join(job_dir, sanitize_name(files.get("summary_txt", ""), "summary_txt"))) if files.get("summary_txt") else ""
        flashcards_payload = (
            self._read_json(safe_join(job_dir, sanitize_name(files.get("flashcards_json", ""), "flashcards_json")))
            if files.get("flashcards_json")
            else []
        )
        flashcards = flashcards_payload if isinstance(flashcards_payload, list) else []
        flashcards_text = "\n".join(
            f"- Q: {str(card.get('front', '')).strip()} | A: {str(card.get('back', '')).strip()}"
            for card in flashcards[:50]
            if isinstance(card, dict)
        )

        metadata = {
            "folder_name": manifest.get("folder_name"),
            "file_name": manifest.get("file_name"),
            "created_at": manifest.get("created_at"),
            "updated_at": manifest.get("updated_at"),
            "status": manifest.get("status", {}),
            "provider": manifest.get("provider"),
            "model": manifest.get("model"),
            "has_visualization": bool(files.get("timeline_png")),
        }
        context = (
            "[METADATA]\n"
            f"{json.dumps(metadata, ensure_ascii=False)}\n\n"
            "[SUMMARY]\n"
            f"{summary}\n\n"
            "[FLASHCARDS]\n"
            f"{flashcards_text}\n\n"
            "[TRANSCRIPT]\n"
            f"{transcript}"
        )
        context = self._trim(context, max_chars)
        self._cache[cache_key] = context
        # keep cache bounded
        if len(self._cache) > 100:
            oldest_key = next(iter(self._cache.keys()))
            self._cache.pop(oldest_key, None)
        return {"context": context, "manifest": manifest, "job_dir": job_dir}
