from __future__ import annotations

import hmac
from typing import Any, Dict

from fastapi import APIRouter, Depends, Header

from app.api.dependencies import get_stt_provider_manager
from app.api.config_routes import _extract_token
from app.core.dependencies import get_config_service
from app.repositories.provider_config_repository import ProviderConfigRepository
from app.schemas.stt_provider_schema import (
    STTProviderConfigPatchRequest,
    STTProviderConfigPublic,
    STTProviderConfigResponse,
    STTProviderHealth,
    STTProviderHealthResponse,
    STTProviderTestRequest,
)
from app.services.provider_health_service import ProviderHealthService
from app.services.stt_provider_manager import STTProviderManager

router = APIRouter(prefix="/api/v1/stt/providers", tags=["stt-providers"])


def _services(
    config_service=Depends(get_config_service),
    manager: STTProviderManager = Depends(get_stt_provider_manager),
):
    repository = ProviderConfigRepository(config_service)
    health = ProviderHealthService(manager=manager, config_service=config_service)
    return config_service, manager, repository, health


def _require_admin_token(config_service, authorization: str | None, x_config_token: str | None) -> None:
    configured = config_service.snapshot().config_admin_token
    if not configured:
        from fastapi import HTTPException

        raise HTTPException(status_code=503, detail="Config API disabled. Set CONFIG_ADMIN_TOKEN.")
    token = _extract_token(authorization, x_config_token)
    if not token or not hmac.compare_digest(token, configured):
        from fastapi import HTTPException

        raise HTTPException(status_code=401, detail="Invalid configuration token.")


def _public_provider_config(raw: Dict[str, Any]) -> STTProviderConfigPublic:
    return STTProviderConfigPublic(
        enabled=bool(raw.get("enabled", True)),
        priority=int(raw.get("priority", 100)),
        model=raw.get("model"),
        endpoint=raw.get("endpoint"),
        api_key_configured=bool(raw.get("api_key")) or bool(raw.get("api_key_env")),
        api_key_env=raw.get("api_key_env"),
        timeout_seconds=int(raw.get("timeout_seconds", 300)),
        concurrency_limit=int(raw.get("concurrency_limit", 1)),
    )


@router.get("")
async def list_stt_providers(services=Depends(_services)):
    _, manager, _, _ = services
    return {"providers": manager.list_available()}


@router.get("/config", response_model=STTProviderConfigResponse)
async def get_stt_provider_config(
    authorization: str | None = Header(default=None),
    x_config_token: str | None = Header(default=None),
    services=Depends(_services),
):
    config_service, _, repository, _ = services
    _require_admin_token(config_service, authorization, x_config_token)
    raw = repository.get_stt_config()
    return STTProviderConfigResponse(
        active_provider=raw["active_provider"],
        fallback_providers=raw["fallback_providers"],
        retry_attempts=raw["retry_attempts"],
        retry_backoff_seconds=raw["retry_backoff_seconds"],
        request_timeout_seconds=raw["request_timeout_seconds"],
        providers={name: _public_provider_config(cfg) for name, cfg in raw["providers"].items()},
    )


@router.put("/config", response_model=STTProviderConfigResponse)
async def update_stt_provider_config(
    body: STTProviderConfigPatchRequest,
    authorization: str | None = Header(default=None),
    x_config_token: str | None = Header(default=None),
    services=Depends(_services),
):
    config_service, _, repository, _ = services
    _require_admin_token(config_service, authorization, x_config_token)

    patch: Dict[str, Any] = {}
    if body.active_provider is not None:
        patch["stt_active_provider"] = body.active_provider
    if body.fallback_providers is not None:
        patch["stt_fallback_providers"] = body.fallback_providers
    if body.retry_attempts is not None:
        patch["stt_retry_attempts"] = body.retry_attempts
    if body.retry_backoff_seconds is not None:
        patch["stt_retry_backoff_seconds"] = body.retry_backoff_seconds
    if body.request_timeout_seconds is not None:
        patch["stt_request_timeout_seconds"] = body.request_timeout_seconds
    if body.providers:
        patch["stt_providers"] = {name: cfg.model_dump(exclude_none=True) for name, cfg in body.providers.items()}

    updated = repository.update_stt_config(patch)
    return STTProviderConfigResponse(
        active_provider=updated["active_provider"],
        fallback_providers=updated["fallback_providers"],
        retry_attempts=updated["retry_attempts"],
        retry_backoff_seconds=updated["retry_backoff_seconds"],
        request_timeout_seconds=updated["request_timeout_seconds"],
        providers={name: _public_provider_config(cfg) for name, cfg in updated["providers"].items()},
    )


@router.post("/test")
async def test_stt_provider(
    body: STTProviderTestRequest,
    authorization: str | None = Header(default=None),
    x_config_token: str | None = Header(default=None),
    services=Depends(_services),
):
    config_service, manager, _, _ = services
    _require_admin_token(config_service, authorization, x_config_token)
    return manager.test_provider(body.provider)


@router.get("/health", response_model=STTProviderHealthResponse)
async def get_stt_provider_health(
    authorization: str | None = Header(default=None),
    x_config_token: str | None = Header(default=None),
    services=Depends(_services),
):
    config_service, _, _, health_service = services
    _require_admin_token(config_service, authorization, x_config_token)
    payload = health_service.get_health()
    return STTProviderHealthResponse(
        active_provider=payload["active_provider"],
        providers=[STTProviderHealth(**item) for item in payload["providers"]],
    )
