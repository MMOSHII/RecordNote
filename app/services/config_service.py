from __future__ import annotations

import hmac
from typing import Any, Dict

from fastapi import HTTPException

from app.core.config import AppSettings
from app.services.config_repository import ConfigRepository


class ConfigService:
    def __init__(self, repository: ConfigRepository) -> None:
        self._repository = repository

    def require_admin_token(self, configured_token: str, provided_token: str | None) -> None:
        if not configured_token:
            raise HTTPException(status_code=503, detail="Config API disabled. Set CONFIG_ADMIN_TOKEN.")
        value = (provided_token or "").strip()
        if not value or not hmac.compare_digest(value, configured_token):
            raise HTTPException(status_code=401, detail="Invalid configuration token.")

    def get_public_config(self) -> Dict[str, Any]:
        return self._repository.get_public()

    def update_config(self, patch: Dict[str, Any]) -> AppSettings:
        if not patch:
            raise HTTPException(status_code=400, detail="Patch cannot be empty.")
        try:
            return self._repository.update(patch)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid config patch: {exc}")

    def reload_config(self) -> AppSettings:
        try:
            return self._repository.reload()
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Failed to reload config: {exc}")

    def reset_config(self) -> AppSettings:
        try:
            return self._repository.reset()
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Failed to reset config: {exc}")
