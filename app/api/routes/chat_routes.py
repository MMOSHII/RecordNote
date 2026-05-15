from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from app.api.dependencies import get_auth_service, get_chat_service, get_ollama_runtime_service
from app.schemas import ChatRequest
from app.services.auth_service import AuthService
from app.services.chat_service import ChatService
from app.services.ollama_runtime_service import OllamaRuntimeService

router = APIRouter(prefix="/api/v1", tags=["chat"])


@router.post("/chat")
async def chat(
    req: ChatRequest,
    auth_service: AuthService = Depends(get_auth_service),
    service: ChatService = Depends(get_chat_service),
    ollama_runtime: OllamaRuntimeService = Depends(get_ollama_runtime_service),
):
    user_id = auth_service.resolve_user(req.google_token)
    history = [{"role": m.role, "content": m.content} for m in req.history] if req.history else []
    result = await ollama_runtime.run(
        provider=req.provider,
        operation=lambda: service.chat(
            user_id=user_id,
            folder_name=req.folder_name,
            file_name=req.file_name,
            question=req.question,
            provider=req.provider,
            model=req.model,
            api_key=req.api_key,
            history=history,
        ),
    )
    return JSONResponse(status_code=200, content=result)
