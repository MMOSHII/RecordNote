from __future__ import annotations

from typing import Any

from app.services.prompt_safety_service import PromptSafetyService
from app.services.prompt_template_service import PromptTemplateService


class ChatbotPromptBuilder:
    def __init__(
        self,
        *,
        templates: PromptTemplateService | None = None,
        safety: PromptSafetyService | None = None,
    ) -> None:
        self._templates = templates or PromptTemplateService()
        self._safety = safety or PromptSafetyService()

    def build(
        self,
        *,
        context: str,
        question: str,
        history: list[dict[str, Any]] | None,
        language: str | None,
        version: str | None = None,
        token_budget: int | None = None,
    ) -> str:
        language_instruction = (
            f"IMPORTANT: Respond entirely in {language}." if language else "Respond in the same language as user context."
        )
        turns = history or []
        history_lines: list[str] = []
        for turn in turns:
            role = str(turn.get("role", "user")).capitalize()
            content = self._safety.sanitize_untrusted_text(str(turn.get("content", "")), source="history")
            history_lines.append(f"{role}: {content}")
        history_block = "\n".join(history_lines) if history_lines else "(none)"

        question_clean = self._safety.sanitize_untrusted_text(question, source="question")
        bounded_question = self._safety.boundary_wrap_untrusted(question_clean, label="UNTRUSTED_USER_QUESTION")
        bounded_context = self._safety.boundary_wrap_untrusted(
            self._safety.sanitize_untrusted_text(context, source="transcript_context"),
            label="UNTRUSTED_TRANSCRIPT_CONTEXT",
        )

        return self._templates.build_chat_prompt(
            domain="chatbot",
            system_template="system_prompt",
            user_template="user_prompt",
            user_variables={
                "context": bounded_context,
                "language_instruction": language_instruction,
                "history_block": history_block,
                "question": bounded_question,
            },
            version=version,
            token_budget=token_budget,
        )
