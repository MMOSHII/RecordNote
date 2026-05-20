from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Header, Query
from fastapi.responses import JSONResponse

from app.api.dependencies import get_auth_service, get_chatbot_service
from app.schemas import ChatbotMessageRequest, ChatbotSessionCreateRequest, RenameTitleRequest
from app.services.auth_service import AuthService
from app.services.chatbot_service import ChatbotService

router = APIRouter(prefix="/api/v1/chat", tags=["chatbot"])


@router.post("/{history_id}/message")
async def post_chat_message(
    history_id: str,
    req: ChatbotMessageRequest,
    google_token: Optional[str] = None,
    authorization: Optional[str] = Header(None),
    auth_service: AuthService = Depends(get_auth_service),
    service: ChatbotService = Depends(get_chatbot_service),
):
    user_id = auth_service.resolve_user_from_auth(google_token=google_token or req.google_token, authorization=authorization)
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
    google_token: Optional[str] = None,
    authorization: Optional[str] = Header(None),
    auth_service: AuthService = Depends(get_auth_service),
    service: ChatbotService = Depends(get_chatbot_service),
):
    user_id = auth_service.resolve_user_from_auth(google_token=google_token, authorization=authorization)
    return JSONResponse(status_code=200, content=service.list_sessions(user_id=user_id, history_id=history_id))


@router.post("/{history_id}/session")
async def create_chat_session(
    history_id: str,
    req: ChatbotSessionCreateRequest,
    google_token: Optional[str] = None,
    authorization: Optional[str] = Header(None),
    auth_service: AuthService = Depends(get_auth_service),
    service: ChatbotService = Depends(get_chatbot_service),
):
    user_id = auth_service.resolve_user_from_auth(google_token=google_token or req.google_token, authorization=authorization)
    return JSONResponse(status_code=200, content=service.create_session(user_id=user_id, history_id=history_id, title=req.title))


@router.get("/session/{session_id}")
async def get_chat_session(
    session_id: str,
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    google_token: Optional[str] = None,
    authorization: Optional[str] = Header(None),
    auth_service: AuthService = Depends(get_auth_service),
    service: ChatbotService = Depends(get_chatbot_service),
):
    user_id = auth_service.resolve_user_from_auth(google_token=google_token, authorization=authorization)
    return JSONResponse(
        status_code=200,
        content=service.get_session(user_id=user_id, session_id=session_id, offset=offset, limit=limit),
    )


@router.delete("/session/{session_id}")
async def delete_chat_session(
    session_id: str,
    google_token: Optional[str] = None,
    authorization: Optional[str] = Header(None),
    auth_service: AuthService = Depends(get_auth_service),
    service: ChatbotService = Depends(get_chatbot_service),
):
    user_id = auth_service.resolve_user_from_auth(google_token=google_token, authorization=authorization)
    return JSONResponse(status_code=200, content=service.delete_session(user_id=user_id, session_id=session_id))


@router.patch("/session/{session_id}/rename")
async def rename_chat_session(
    session_id: str,
    req: RenameTitleRequest,
    google_token: Optional[str] = None,
    authorization: Optional[str] = Header(None),
    auth_service: AuthService = Depends(get_auth_service),
    service: ChatbotService = Depends(get_chatbot_service),
):
    user_id = auth_service.resolve_user_from_auth(google_token=google_token, authorization=authorization)
    return JSONResponse(status_code=200, content=service.rename_session(user_id=user_id, session_id=session_id, title=req.title))
