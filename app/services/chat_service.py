from __future__ import annotations

import logging
import os
from typing import Any, Dict, Optional

from fastapi import HTTPException

from app.core.security_exceptions import SecurityValidationError
from app.services.prompt_safety_service import PromptSafetyService
from app.core.config import RuntimeConfigService
from app.services.manifest_service import ManifestService
from app.utils.language_utils import detect_job_language
from app.utils.path_utils import safe_join, sanitize_name


class ChatService:
    def __init__(self, *, config_service: RuntimeConfigService, manifest_service: ManifestService) -> None:
        self._config_service = config_service
        self._manifest_service = manifest_service
        self._prompt_safety = PromptSafetyService()
        self._logger = logging.getLogger(__name__)

    @staticmethod
    def _make_provider(name: str, model: Optional[str], api_key: Optional[str]):
        from app.utils import make_provider

        return make_provider(name, model=model, api_key=api_key)

    @staticmethod
    def _build_timestamped_context(path: str) -> str:
        from app.utils import build_timestamped_context

        return build_timestamped_context(path)

    @staticmethod
    def _chat_with_transcript(llm, context: str, question: str, history, language: str) -> str:
        from app.utils import chat_with_transcript

        return chat_with_transcript(llm, context, question, history=history, language=language)

    @staticmethod
    def _detect_dominant_language(json_path: str):
        from app.utils import detect_dominant_language

        return detect_dominant_language(json_path)

    def chat(
        self,
        *,
        user_id: str,
        folder_name: str,
        file_name: str,
        question: str,
        provider: str,
        model: Optional[str],
        api_key: Optional[str],
        history: list[dict[str, str]],
    ) -> Dict[str, Any]:
        folder_name = sanitize_name(folder_name, "folder_name")
        file_name = sanitize_name(file_name, "file_name")
        try:
            question = self._prompt_safety.ensure_safe_input(
                question,
                field_name="question",
                source="chat_question",
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except SecurityValidationError:
            raise
        safe_question = self._prompt_safety.sanitize_untrusted_text(question, source="chat_question")
        job_dir = safe_join(self._config_service.snapshot().base_dir, user_id, folder_name)
        self._manifest_service.read(job_dir)
        json_transcript = safe_join(job_dir, f"{file_name}.json")
        if not os.path.exists(json_transcript):
            raise HTTPException(status_code=404, detail="JSON transcript not found. Run transcription first.")
        llm = self._make_provider(provider, model=model, api_key=api_key)
        context = self._build_timestamped_context(json_transcript)
        dominant_language = detect_job_language(
            job_dir=job_dir,
            file_name=file_name,
            safe_join=safe_join,
            detect_dominant_language=self._detect_dominant_language,
        )
        answer = self._chat_with_transcript(
            llm,
            context,
            safe_question,
            history=history,
            language=dominant_language,
        )
        self._logger.info(
            "Chat response generated",
            extra={"event": "chat_response_generated", "provider": provider, "history_len": len(history or [])},
        )
        return {"question": safe_question, "answer": answer}
