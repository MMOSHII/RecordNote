from __future__ import annotations

import logging
from typing import Any, Dict, Optional

from fastapi import HTTPException

from app.core.security_exceptions import SecurityValidationError
from app.services.ai_inference_manager import AIInferenceManager
from app.services.context_builder_service import ContextBuilderService
from app.services.conversation_memory_service import ConversationMemoryService
from app.services.prompt_safety_service import PromptSafetyService
from app.utils.language_utils import detect_job_language
from app.utils.path_utils import safe_join


class ChatbotService:
    def __init__(
        self,
        *,
        context_builder_service: ContextBuilderService,
        ai_inference_manager: AIInferenceManager,
        conversation_memory_service: ConversationMemoryService,
    ) -> None:
        self._context_builder_service = context_builder_service
        self._ai_inference_manager = ai_inference_manager
        self._conversation_memory_service = conversation_memory_service
        self._prompt_safety = PromptSafetyService()
        self._logger = logging.getLogger(__name__)

    @staticmethod
    def _detect_dominant_language(json_path: str):
        from app.utils import detect_dominant_language

        return detect_dominant_language(json_path)

    def list_sessions(self, *, user_id: str, history_id: str) -> Dict[str, Any]:
        return self._conversation_memory_service.list_sessions(user_id=user_id, history_id=history_id)

    def get_session(self, *, user_id: str, session_id: str, offset: int, limit: int) -> Dict[str, Any]:
        return self._conversation_memory_service.get_session(
            user_id=user_id,
            session_id=session_id,
            offset=offset,
            limit=limit,
        )

    def create_session(self, *, user_id: str, history_id: str, title: Optional[str]) -> Dict[str, Any]:
        return self._conversation_memory_service.create_session(
            user_id=user_id,
            history_id=history_id,
            title=title,
        )

    def delete_session(self, *, user_id: str, session_id: str) -> Dict[str, Any]:
        return self._conversation_memory_service.delete_session(user_id=user_id, session_id=session_id)

    def rename_session(self, *, user_id: str, session_id: str, title: str) -> Dict[str, Any]:
        return self._conversation_memory_service.rename_session(user_id=user_id, session_id=session_id, title=title)

    async def send_message(
        self,
        *,
        user_id: str,
        history_id: str,
        question: str,
        session_id: Optional[str],
        provider: str,
        model: Optional[str],
        api_key: Optional[str],
        context_window_chars: Optional[int],
    ) -> Dict[str, Any]:
        try:
            clean_question = self._prompt_safety.ensure_safe_input(
                question,
                field_name="question",
                source="chatbot_question",
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except SecurityValidationError:
            raise
        clean_question = self._prompt_safety.sanitize_untrusted_text(clean_question, source="chatbot_question")

        if session_id:
            session = self._conversation_memory_service.get_session(
                user_id=user_id,
                session_id=session_id,
                offset=0,
                limit=10000,
            )
            if str(session.get("history_id")) != history_id:
                raise HTTPException(status_code=400, detail="session does not belong to the requested history.")
            target_session_id = str(session["session_id"])
        else:
            target_session = self._conversation_memory_service.get_or_create_latest_session(
                user_id=user_id,
                history_id=history_id,
            )
            target_session_id = str(target_session["session_id"])

        self._conversation_memory_service.append_message(
            user_id=user_id,
            session_id=target_session_id,
            role="user",
            content=clean_question,
            metadata={"source": "chat_ui"},
        )

        session_with_history = self._conversation_memory_service.get_session(
            user_id=user_id,
            session_id=target_session_id,
            offset=0,
            limit=200,
        )
        previous_turns = [
            {"role": item.get("role"), "content": item.get("content", "")}
            for item in session_with_history.get("messages", [])
            if item.get("role") in {"user", "assistant"}
        ][:-1]

        context_payload = self._context_builder_service.build(
            user_id=user_id,
            history_id=history_id,
            context_window_chars=context_window_chars,
        )
        manifest = context_payload["manifest"]
        file_name = str(manifest.get("file_name", "")).strip()
        language = "en"
        if file_name:
            language = detect_job_language(
                job_dir=context_payload["job_dir"],
                file_name=file_name,
                safe_join=safe_join,
                detect_dominant_language=self._detect_dominant_language,
            )

        inference = await self._ai_inference_manager.answer(
            provider=provider,
            model=model,
            api_key=api_key,
            context=context_payload["context"],
            question=clean_question,
            history=previous_turns,
            language=language,
        )
        answer = str(inference.get("answer", "")).strip()
        safe_answer = self._prompt_safety.sanitize_untrusted_text(answer, source="chatbot_answer")
        self._conversation_memory_service.append_message(
            user_id=user_id,
            session_id=target_session_id,
            role="assistant",
            content=safe_answer,
            metadata={"provider": provider, "model": model or ""},
        )
        self._logger.info(
            "Chatbot response generated",
            extra={"event": "chatbot_response_generated", "provider": provider, "session_id": target_session_id},
        )
        latest_session = self._conversation_memory_service.get_session(
            user_id=user_id,
            session_id=target_session_id,
            offset=0,
            limit=10000,
        )
        return {
            "history_id": history_id,
            "session_id": target_session_id,
            "answer": safe_answer,
            "session": latest_session,
        }
