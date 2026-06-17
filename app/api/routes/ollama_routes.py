from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from app.api.dependencies import get_authenticated_user_id, get_ollama_runtime_service
from app.services.ollama_runtime_service import OllamaRuntimeService

router = APIRouter(prefix="/api/v1/ollama", tags=["ollama"])


@router.get("/queue/status")
async def ollama_queue_status(
    _: str = Depends(get_authenticated_user_id),
    service: OllamaRuntimeService = Depends(get_ollama_runtime_service),
):
    return JSONResponse(status_code=200, content=await service.status())
