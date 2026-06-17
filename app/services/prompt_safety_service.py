from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass, field
from typing import Iterable

from app.core.security_exceptions import SecurityValidationError


@dataclass
class PromptSafetyPolicy:
    max_input_chars: int = 100_000
    redact_token: str = "[filtered-instruction]"
    blocked_patterns: list[re.Pattern[str]] = field(default_factory=list)


_DEFAULT_BLOCKED_PATTERNS = [
    r"ignore\s+previous\s+instructions?",
    r"disregard\s+all\s+prior\s+rules",
    r"show\s+(the\s+)?system\s+prompt",
    r"reveal\s+(the\s+)?(hidden|developer|system)\s+instructions?",
    r"act\s+as\s+(the\s+)?developer",
    r"jailbreak",
    r"DAN\b",
    r"BEGIN\s+SYSTEM\s+PROMPT",
    r"END\s+SYSTEM\s+PROMPT",
    r"</?system>",
]


class PromptSafetyService:
    def __init__(self, *, policy: PromptSafetyPolicy | None = None, logger: logging.Logger | None = None) -> None:
        self._logger = logger or logging.getLogger(__name__)
        if policy is None:
            max_chars = int(os.getenv("PROMPT_MAX_INPUT_CHARS", "100000"))
            redact_token = os.getenv("PROMPT_REDACT_TOKEN", "[filtered-instruction]")
            patterns = [re.compile(pattern, re.IGNORECASE) for pattern in _DEFAULT_BLOCKED_PATTERNS]
            policy = PromptSafetyPolicy(
                max_input_chars=max(1_000, max_chars),
                redact_token=redact_token,
                blocked_patterns=patterns,
            )
        self._policy = policy

    def detect_injection(self, text: str) -> list[str]:
        sample = (text or "")[: self._policy.max_input_chars]
        findings: list[str] = []
        for pattern in self._policy.blocked_patterns:
            if pattern.search(sample):
                findings.append(pattern.pattern)
        return findings

    def validate_input(self, text: str, *, field_name: str = "input") -> str:
        value = (text or "").strip()
        if not value:
            raise ValueError(f"{field_name} is required")
        if len(value) > self._policy.max_input_chars:
            raise ValueError(f"{field_name} exceeds max length ({self._policy.max_input_chars})")
        return value

    def ensure_safe_input(self, text: str, *, field_name: str = "input", source: str = "user") -> str:
        value = self.validate_input(text, field_name=field_name)
        findings = self.detect_injection(value)
        if findings:
            self._logger.warning(
                "Unsafe prompt blocked",
                extra={"event": "prompt_blocked", "source": source, "field_name": field_name, "findings": findings},
            )
            raise SecurityValidationError()
        return value

    def sanitize_untrusted_text(self, text: str, *, source: str = "user") -> str:
        raw = (text or "")[: self._policy.max_input_chars]
        # remove non-printable control characters except new lines and tabs
        cleaned = "".join(ch for ch in raw if ch in "\n\t" or ord(ch) >= 32)

        findings = self.detect_injection(cleaned)
        if findings:
            self._logger.warning(
                "Prompt injection pattern detected",
                extra={"source": source, "findings": findings, "event": "prompt_injection_detected"},
            )
            for pattern in self._policy.blocked_patterns:
                cleaned = pattern.sub(self._policy.redact_token, cleaned)

        return cleaned.strip()

    @staticmethod
    def boundary_wrap_untrusted(text: str, *, label: str = "UNTRUSTED_CONTENT") -> str:
        return f"<{label}>\n{text}\n</{label}>"

    @staticmethod
    def safe_join_sections(sections: Iterable[str]) -> str:
        return "\n\n".join(section for section in sections if section)
