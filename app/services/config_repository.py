from __future__ import annotations

from typing import Any, Dict

from app.core.config import AppSettings, RuntimeConfigService


class ConfigRepository:
    def __init__(self, config_service: RuntimeConfigService) -> None:
        self._config_service = config_service

    def get_public(self) -> Dict[str, Any]:
        return self._config_service.to_public_dict()

    def update(self, patch: Dict[str, Any]) -> AppSettings:
        return self._config_service.update(patch)

    def reload(self) -> AppSettings:
        return self._config_service.reload()

    def reset(self) -> AppSettings:
        return self._config_service.reset_to_defaults()

