from __future__ import annotations

from app.services.prompt_template_service import PromptTemplateService


class FlashcardPromptBuilder:
    def __init__(self, *, templates: PromptTemplateService | None = None) -> None:
        self._templates = templates or PromptTemplateService()

    def build(self, *, context: str, count: int, language: str, version: str | None = None, token_budget: int | None = None) -> str:
        return self._templates.build_chat_prompt(
            domain="flashcards",
            system_template="system_prompt",
            user_template="user_prompt",
            user_variables={"context": context, "count": count, "language": language},
            version=version,
            token_budget=token_budget,
        )
