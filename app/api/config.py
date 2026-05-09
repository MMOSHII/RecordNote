from __future__ import annotations

import hmac
from typing import Any, Dict

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from app.core.config import AppSettings, RuntimeConfigService
from app.core.dependencies import get_config_service


router = APIRouter(prefix="/api/v1/config", tags=["config"])


class ConfigPatchRequest(BaseModel):
    patch: Dict[str, Any] = Field(default_factory=dict)


def _require_admin_token(
    authorization: str | None = Header(default=None),
    x_config_token: str | None = Header(default=None),
    config_service: RuntimeConfigService = Depends(get_config_service),
) -> None:
    settings = config_service.snapshot()
    configured = settings.config_admin_token
    if not configured:
        raise HTTPException(status_code=503, detail="Config API disabled. Set CONFIG_ADMIN_TOKEN.")

    bearer = ""
    if authorization and authorization.lower().startswith("bearer "):
        bearer = authorization[7:].strip()

    provided = (x_config_token or bearer or "").strip()
    if not provided or not hmac.compare_digest(provided, configured):
        raise HTTPException(status_code=401, detail="Invalid configuration token.")


@router.get("", dependencies=[Depends(_require_admin_token)])
async def get_runtime_config(config_service: RuntimeConfigService = Depends(get_config_service)):
    return {"config": config_service.to_public_dict()}


@router.put("", dependencies=[Depends(_require_admin_token)])
async def update_runtime_config(
    body: ConfigPatchRequest,
    config_service: RuntimeConfigService = Depends(get_config_service),
):
    if not body.patch:
        raise HTTPException(status_code=400, detail="Patch cannot be empty.")

    try:
        updated = config_service.update(body.patch)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid config patch: {exc}")

    return {"message": "Configuration updated", "config": _safe_model_dump(updated)}


@router.post("/reload", dependencies=[Depends(_require_admin_token)])
async def reload_runtime_config(config_service: RuntimeConfigService = Depends(get_config_service)):
    try:
        updated = config_service.reload()
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to reload config: {exc}")
    return {"message": "Configuration reloaded", "config": _safe_model_dump(updated)}


def _safe_model_dump(settings: AppSettings) -> Dict[str, Any]:
    data = settings.model_dump()
    data["config_admin_token"] = "***"
    data["webhook_secret"] = "***" if data.get("webhook_secret") else ""
    data["api_tokens"] = "[configured]" if data.get("api_tokens") else ""
    return data
