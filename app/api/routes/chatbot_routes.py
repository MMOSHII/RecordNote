from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse

from app.api.dependencies import get_authenticated_user_id, get_chatbot_service
from app.schemas import ChatbotMessageRequest, ChatbotSessionCreateRequest, RenameTitleRequest
from app.services.chatbot_service import ChatbotService

router = APIRouter(prefix="/api/v1/chat", tags=["chatbot"])


@router.post("/{history_id}/message")
async def post_chat_message(
    history_id: str,
    req: ChatbotMessageRequest,
    user_id: str = Depends(get_authenticated_user_id),
    service: ChatbotService = Depends(get_chatbot_service),
):
    result = await service.send_message(
        user_id=user_id,
        history_id=history_id,
        question=req.question,
        session_id=req.session_id,
        provider=req.provider,
        model=req.model,
        api_key=req.api_key,
        context_window_chars=req.context_window_chars,
    )
    return JSONResponse(status_code=200, content=result)


@router.get("/{history_id}/sessions")
async def list_chat_sessions(
    history_id: str,
    user_id: str = Depends(get_authenticated_user_id),
    service: ChatbotService = Depends(get_chatbot_service),
):
    return JSONResponse(status_code=200, content=service.list_sessions(user_id=user_id, history_id=history_id))


@router.post("/{history_id}/session")
async def create_chat_session(
    history_id: str,
    req: ChatbotSessionCreateRequest,
    user_id: str = Depends(get_authenticated_user_id),
    service: ChatbotService = Depends(get_chatbot_service),
):
    return JSONResponse(status_code=200, content=service.create_session(user_id=user_id, history_id=history_id, title=req.title))


@router.get("/session/{session_id}")
async def get_chat_session(
    session_id: str,
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    user_id: str = Depends(get_authenticated_user_id),
    service: ChatbotService = Depends(get_chatbot_service),
):
    return JSONResponse(
        status_code=200,
        content=service.get_session(user_id=user_id, session_id=session_id, offset=offset, limit=limit),
    )


@router.delete("/session/{session_id}")
async def delete_chat_session(
    session_id: str,
    user_id: str = Depends(get_authenticated_user_id),
    service: ChatbotService = Depends(get_chatbot_service),
):
    return JSONResponse(status_code=200, content=service.delete_session(user_id=user_id, session_id=session_id))


@router.patch("/session/{session_id}/rename")
async def rename_chat_session(
    session_id: str,
    req: RenameTitleRequest,
    user_id: str = Depends(get_authenticated_user_id),
    service: ChatbotService = Depends(get_chatbot_service),
):
    return JSONResponse(status_code=200, content=service.rename_session(user_id=user_id, session_id=session_id, title=req.title))
