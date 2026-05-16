from __future__ import annotations

from app.services.prompt_template_service import PromptTemplateService


class TranscriptionPromptBuilder:
    def __init__(self, *, templates: PromptTemplateService | None = None) -> None:
        self._templates = templates or PromptTemplateService()

    def build_correction_prompt(self, *, input_json: str, version: str | None = None, token_budget: int | None = None) -> str:
        return self._templates.build_chat_prompt(
            domain="transcription",
            system_template="system_prompt",
            user_template="correction_user_prompt",
            user_variables={"input_json": input_json},
            version=version,
            token_budget=token_budget,
        )
