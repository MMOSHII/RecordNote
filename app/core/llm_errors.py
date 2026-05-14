from __future__ import annotations

import math
import re
from dataclasses import dataclass

from fastapi.responses import JSONResponse


@dataclass(slots=True)
class LLMProviderError(Exception):
    provider: str
    model: str | None
    message: str
    status_code: int = 502
    retry_after_seconds: int | None = None

    def __str__(self) -> str:
        return self.message


@dataclass(slots=True)
class LLMQuotaExceededError(LLMProviderError):
    status_code: int = 429
    daily_limit_exhausted: bool = False


def normalize_provider_exception(provider: str, model: str | None, exc: Exception) -> LLMProviderError:
    message = str(exc).strip() or exc.__class__.__name__
    lowered = message.lower()

    if provider.lower() == "gemini":
        retry_after = _extract_retry_after_seconds(message)
        daily_limit_exhausted = _is_daily_limit_exhausted(lowered)
        if "quota exceeded" in lowered or "429" in lowered or "resource_exhausted" in lowered:
            guidance = (
                f"Gemini quota exceeded for model '{model or 'unknown'}'. "
                "Check Gemini API quota/billing or switch to another configured provider."
            )
            if retry_after is not None and not daily_limit_exhausted:
                guidance += f" Retry after about {retry_after} seconds."
            if daily_limit_exhausted:
                guidance += " Daily quota appears exhausted, so waiting alone may not resolve it."
            return LLMQuotaExceededError(
                provider=provider,
                model=model,
                message=guidance,
                retry_after_seconds=retry_after,
                daily_limit_exhausted=daily_limit_exhausted,
            )

    return LLMProviderError(
        provider=provider,
        model=model,
        message=f"{provider.capitalize()} request failed: {message}",
    )


def llm_provider_error_to_response(exc: LLMProviderError) -> JSONResponse:
    headers: dict[str, str] = {}
    if exc.retry_after_seconds is not None and exc.status_code == 429:
        headers["Retry-After"] = str(exc.retry_after_seconds)

    content = {
        "detail": exc.message,
        "error_code": "llm_quota_exceeded" if exc.status_code == 429 else "llm_provider_error",
        "provider": exc.provider,
    }
    if exc.model:
        content["model"] = exc.model
    if exc.retry_after_seconds is not None:
        content["retry_after_seconds"] = exc.retry_after_seconds

    if isinstance(exc, LLMQuotaExceededError):
        content["daily_limit_exhausted"] = exc.daily_limit_exhausted

    return JSONResponse(status_code=exc.status_code, content=content, headers=headers)


def _extract_retry_after_seconds(message: str) -> int | None:
    patterns = [
        r"Please retry in\s+([0-9]+(?:\.[0-9]+)?)s",
        r"retry_delay\s*\{\s*seconds:\s*([0-9]+)\s*\}",
    ]
    for pattern in patterns:
        match = re.search(pattern, message, re.IGNORECASE | re.DOTALL)
        if match:
            return max(1, math.ceil(float(match.group(1))))
    return None


def _is_daily_limit_exhausted(lowered_message: str) -> bool:
    return (
        "perday" in lowered_message
        or "requestsperday" in lowered_message
        or "daily quota" in lowered_message
    )
