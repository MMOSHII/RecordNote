from __future__ import annotations

import logging
from string import Formatter
from typing import Any

from app.services.prompt_loader_service import PromptLoaderService
from app.services.prompt_safety_service import PromptSafetyService


class PromptTemplateService:
    def __init__(
        self,
        *,
        loader: PromptLoaderService | None = None,
        safety: PromptSafetyService | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self._loader = loader or PromptLoaderService()
        self._safety = safety or PromptSafetyService()
        self._logger = logger or logging.getLogger(__name__)

    @staticmethod
    def _required_fields(template: str) -> set[str]:
        fields = set()
        for _, field_name, _, _ in Formatter().parse(template):
            if field_name:
                fields.add(field_name)
        return fields

    @staticmethod
    def _estimate_tokens(text: str) -> int:
        # rough estimate for local budget guarding
        return max(1, len(text) // 4)

    def _sanitize_vars(self, variables: dict[str, Any]) -> dict[str, Any]:
        output: dict[str, Any] = {}
        for key, value in variables.items():
            if isinstance(value, str):
                output[key] = self._safety.sanitize_untrusted_text(value, source=f"var:{key}")
            else:
                output[key] = value
        return output

    def render(
        self,
        *,
        domain: str,
        template_name: str,
        variables: dict[str, Any],
        version: str | None = None,
        token_budget: int | None = None,
    ) -> str:
        template = self._loader.load(domain=domain, template_name=template_name, version=version)
        clean_vars = self._sanitize_vars(variables)
        required = self._required_fields(template)
        missing = sorted(field for field in required if field not in clean_vars)
        if missing:
            raise KeyError(f"Missing prompt variables for {domain}/{template_name}: {', '.join(missing)}")

        rendered = template.format(**clean_vars)
        if token_budget and token_budget > 0:
            estimate = self._estimate_tokens(rendered)
            if estimate > token_budget:
                max_chars = max(128, token_budget * 4)
                rendered = rendered[:max_chars] + "\n...[truncated due to token budget]"
                self._logger.debug(
                    "Prompt token budget truncation applied",
                    extra={
                        "event": "prompt_budget_truncated",
                        "domain": domain,
                        "template": template_name,
                        "estimated_tokens": estimate,
                        "budget": token_budget,
                    },
                )
        return rendered

    def build_chat_prompt(
        self,
        *,
        domain: str,
        system_template: str,
        user_template: str,
        user_variables: dict[str, Any],
        version: str | None = None,
        token_budget: int | None = None,
    ) -> str:
        system_prompt = self.render(
            domain=domain,
            template_name=system_template,
            variables={},
            version=version,
        )
        user_prompt = self.render(
            domain=domain,
            template_name=user_template,
            variables=user_variables,
            version=version,
            token_budget=token_budget,
        )
        return f"{system_prompt}\n\n{user_prompt}"
