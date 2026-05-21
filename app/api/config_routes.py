from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel, Field

from app.core.config import AppSettings, RuntimeConfigService
from app.core.dependencies import get_config_service
from app.services.config_repository import ConfigRepository
from app.services.config_service import ConfigService

router = APIRouter(prefix="/api/v1/config", tags=["config"])


class ConfigPatchRequest(BaseModel):
    patch: Dict[str, Any] = Field(default_factory=dict)


def _get_config_management_service(
    config_service: RuntimeConfigService = Depends(get_config_service),
) -> tuple[ConfigService, RuntimeConfigService]:
    repository = ConfigRepository(config_service)
    return ConfigService(repository), config_service


def _extract_token(authorization: str | None, x_config_token: str | None) -> str:
    bearer = ""
    if authorization and authorization.lower().startswith("bearer "):
        bearer = authorization[7:].strip()
    return (x_config_token or bearer or "").strip()


def _safe_model_dump(settings: AppSettings) -> Dict[str, Any]:
    data = settings.model_dump()
    data["config_admin_token"] = "***"
    data["webhook_secret"] = "***" if data.get("webhook_secret") else ""
    data["api_tokens"] = "[configured]" if data.get("api_tokens") else ""
    data["llm_api_key_configured"] = bool(data.get("llm_api_key"))
    data["llm_api_key"] = "***" if data.get("llm_api_key") else ""
    providers = data.get("stt_providers") or {}
    for provider_name, provider_cfg in providers.items():
        has_key = bool(provider_cfg.get("api_key")) or bool(provider_cfg.get("api_key_env"))
        providers[provider_name]["api_key"] = "***" if has_key else ""
        providers[provider_name]["api_key_configured"] = has_key
    data["stt_providers"] = providers
    return data


@router.get("")
async def get_runtime_config(
    authorization: str | None = Header(default=None),
    x_config_token: str | None = Header(default=None),
    services: tuple[ConfigService, RuntimeConfigService] = Depends(_get_config_management_service),
):
    config_service, runtime = services
    token = _extract_token(authorization, x_config_token)
    config_service.require_admin_token(runtime.snapshot().config_admin_token, token)
    return {"config": config_service.get_public_config()}


@router.put("")
async def update_runtime_config(
    body: ConfigPatchRequest,
    authorization: str | None = Header(default=None),
    x_config_token: str | None = Header(default=None),
    services: tuple[ConfigService, RuntimeConfigService] = Depends(_get_config_management_service),
):
    config_service, runtime = services
    token = _extract_token(authorization, x_config_token)
    config_service.require_admin_token(runtime.snapshot().config_admin_token, token)
    updated = config_service.update_config(body.patch)
    return {"message": "Configuration updated", "config": _safe_model_dump(updated)}


@router.post("/reload")
async def reload_runtime_config(
    authorization: str | None = Header(default=None),
    x_config_token: str | None = Header(default=None),
    services: tuple[ConfigService, RuntimeConfigService] = Depends(_get_config_management_service),
):
    config_service, runtime = services
    token = _extract_token(authorization, x_config_token)
    config_service.require_admin_token(runtime.snapshot().config_admin_token, token)
    updated = config_service.reload_config()
    return {"message": "Configuration reloaded", "config": _safe_model_dump(updated)}


@router.post("/reset")
async def reset_runtime_config(
    authorization: str | None = Header(default=None),
    x_config_token: str | None = Header(default=None),
    services: tuple[ConfigService, RuntimeConfigService] = Depends(_get_config_management_service),
):
    config_service, runtime = services
    token = _extract_token(authorization, x_config_token)
    config_service.require_admin_token(runtime.snapshot().config_admin_token, token)
    updated = config_service.reset_config()
    return {"message": "Configuration reset", "config": _safe_model_dump(updated)}
