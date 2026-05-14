from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from app.api.dependencies import get_auth_service, get_flashcard_service
from app.schemas import FlashcardsRequest
from app.services.auth_service import AuthService
from app.services.flashcard_service import FlashcardService

router = APIRouter(prefix="/api/v1", tags=["flashcards"])


@router.post("/flashcards")
async def create_flashcards(
    req: FlashcardsRequest,
    auth_service: AuthService = Depends(get_auth_service),
    service: FlashcardService = Depends(get_flashcard_service),
):
    user_id = auth_service.resolve_user(req.google_token)
    result = service.generate(
        user_id=user_id,
        folder_name=req.folder_name,
        file_name=req.file_name,
        provider=req.provider,
        model=req.model,
        api_key=req.api_key,
        count=req.count,
    )
    return JSONResponse(status_code=200, content={"message": "Flashcards generated", **result})
