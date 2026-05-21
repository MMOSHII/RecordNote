from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from app.api.dependencies import get_auth_service, get_processing_lock_service, get_translation_service
from app.schemas import TranslateRequest
from app.services.auth_service import AuthService
from app.services.processing_lock_service import ProcessingLockService
from app.services.translation_service import TranslationService

router = APIRouter(prefix="/api/v1", tags=["translation"])


@router.post("/translate")
async def translate_outputs(
    req: TranslateRequest,
    auth_service: AuthService = Depends(get_auth_service),
    service: TranslationService = Depends(get_translation_service),
    processing_lock: ProcessingLockService = Depends(get_processing_lock_service),
):
    user_id = auth_service.resolve_user(req.google_token)
    result = await processing_lock.run_with_lock(
        user_id=user_id,
        job_type="translate",
        operation=lambda: run_in_threadpool(
            service.translate_outputs,
            user_id=user_id,
            folder_name=req.folder_name,
            file_name=req.file_name,
            source_language=req.source_language,
            target_language=req.target_language,
            ct2_model=req.ct2_model,
            selected_files=req.files,
        ),
    )
    return JSONResponse(status_code=200, content={"message": "Translation complete", **result})
