from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Header
from fastapi.responses import JSONResponse

from app.api.dependencies import get_auth_service, get_ollama_runtime_service
from app.services.auth_service import AuthService
from app.services.ollama_runtime_service import OllamaRuntimeService

router = APIRouter(prefix="/api/v1/ollama", tags=["ollama"])


@router.get("/queue/status")
async def ollama_queue_status(
    google_token: Optional[str] = None,
    authorization: Optional[str] = Header(None),
    auth_service: AuthService = Depends(get_auth_service),
    service: OllamaRuntimeService = Depends(get_ollama_runtime_service),
):
    auth_service.resolve_user_from_auth(google_token=google_token, authorization=authorization)
    return JSONResponse(status_code=200, content=await service.status())

