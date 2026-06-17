from __future__ import annotations

import json
import os
from typing import Any, Dict, Optional

from fastapi import HTTPException

from app.core.config import RuntimeConfigService
from app.services.manifest_service import ManifestService
from app.utils.file_utils import now_iso
from app.utils.language_utils import detect_job_language
from app.utils.path_utils import safe_join, sanitize_name


class FlashcardService:
    def __init__(self, *, config_service: RuntimeConfigService, manifest_service: ManifestService) -> None:
        self._config_service = config_service
        self._manifest_service = manifest_service

    @staticmethod
    def _make_provider(name: str, model: Optional[str], api_key: Optional[str]):
        from app.utils import make_provider

        return make_provider(name, model=model, api_key=api_key)

    @staticmethod
    def _build_timestamped_context(path: str) -> str:
        from app.utils import build_timestamped_context

        return build_timestamped_context(path)

    @staticmethod
    def _generate_flashcards(llm, context: str, count: int, language: str):
        from app.utils import generate_flashcards

        return generate_flashcards(llm, context, count=count, language=language)

    @staticmethod
    def _detect_dominant_language(json_path: str):
        from app.utils import detect_dominant_language

        return detect_dominant_language(json_path)

    def generate(
        self,
        *,
        user_id: str,
        folder_name: str,
        file_name: str,
        provider: str,
        model: Optional[str],
        api_key: Optional[str],
        count: int,
    ) -> Dict[str, Any]:
        folder_name = sanitize_name(folder_name, "folder_name")
        file_name = sanitize_name(file_name, "file_name")
        job_dir = safe_join(self._config_service.snapshot().base_dir, user_id, folder_name)
        manifest = self._manifest_service.read(job_dir)
        json_transcript = safe_join(job_dir, f"{file_name}.json")
        if not os.path.exists(json_transcript):
            raise HTTPException(status_code=404, detail="JSON transcript not found. Run transcription first.")
        llm = self._make_provider(provider, model=model, api_key=api_key)
        context = self._build_timestamped_context(json_transcript)
        language = detect_job_language(
            job_dir=job_dir,
            file_name=file_name,
            safe_join=safe_join,
            detect_dominant_language=self._detect_dominant_language,
        )
        flashcards = self._generate_flashcards(llm, context, count=count, language=language)
        flashcards_name = f"{file_name}_flashcards.json"
        flashcards_path = safe_join(job_dir, flashcards_name)
        with open(flashcards_path, "w", encoding="utf-8") as handle:
            json.dump(flashcards, handle, ensure_ascii=False, indent=2)
        manifest.setdefault("files", {})["flashcards_json"] = flashcards_name
        manifest.setdefault("status", {})["flashcards"] = "done"
        manifest["updated_at"] = now_iso()
        self._manifest_service.write(job_dir, manifest)
        return {"file_name": file_name, "flashcards": flashcards}
