from __future__ import annotations

from app.services.prompt_template_service import PromptTemplateService


class SummaryPromptBuilder:
    def __init__(self, *, templates: PromptTemplateService | None = None) -> None:
        self._templates = templates or PromptTemplateService()

    def build_chunk_prompt(self, *, chunk: str, language: str, version: str | None = None, token_budget: int | None = None) -> str:
        return self._templates.build_chat_prompt(
            domain="summary",
            system_template="system_prompt",
            user_template="chunk_user_prompt",
            user_variables={"chunk": chunk, "language": language},
            version=version,
            token_budget=token_budget,
        )

    def build_final_prompt(
        self,
        *,
        combined: str,
        language: str,
        version: str | None = None,
        token_budget: int | None = None,
    ) -> str:
        return self._templates.build_chat_prompt(
            domain="summary",
            system_template="system_prompt",
            user_template="final_user_prompt",
            user_variables={"combined": combined, "language": language},
            version=version,
            token_budget=token_budget,
        )
