from __future__ import annotations

from typing import Any, Dict

from app.core.config import RuntimeConfigService
from app.services.stt_provider_manager import STTProviderManager


class ProviderHealthService:
    def __init__(self, manager: STTProviderManager, config_service: RuntimeConfigService) -> None:
        self._manager = manager
        self._config_service = config_service

    def get_health(self) -> Dict[str, Any]:
        settings = self._config_service.snapshot()
        return {
            "active_provider": settings.stt_active_provider,
            "providers": self._manager.health(),
        }
