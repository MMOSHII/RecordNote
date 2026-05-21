from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict

from app.core.config import RuntimeConfigService


class ProviderConfigRepository:
    def __init__(self, config_service: RuntimeConfigService) -> None:
        self._config_service = config_service

    def get_stt_config(self) -> Dict[str, Any]:
        snapshot = self._config_service.snapshot()
        return {
            "active_provider": snapshot.stt_active_provider,
            "fallback_providers": list(snapshot.stt_fallback_providers),
            "retry_attempts": snapshot.stt_retry_attempts,
            "retry_backoff_seconds": snapshot.stt_retry_backoff_seconds,
            "request_timeout_seconds": snapshot.stt_request_timeout_seconds,
            "providers": deepcopy(snapshot.stt_providers),
        }

    def update_stt_config(self, patch: Dict[str, Any]) -> Dict[str, Any]:
        settings = self._config_service.update(patch)
        return {
            "active_provider": settings.stt_active_provider,
            "fallback_providers": list(settings.stt_fallback_providers),
            "retry_attempts": settings.stt_retry_attempts,
            "retry_backoff_seconds": settings.stt_retry_backoff_seconds,
            "request_timeout_seconds": settings.stt_request_timeout_seconds,
            "providers": deepcopy(settings.stt_providers),
        }
