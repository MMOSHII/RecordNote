from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from app.api.dependencies import (
    get_auth_service,
    get_ollama_runtime_service,
    get_processing_lock_service,
    get_summary_service,
)
from app.schemas import SummarizeRequest
from app.services.auth_service import AuthService
from app.services.ollama_runtime_service import OllamaRuntimeService
from app.services.processing_lock_service import ProcessingLockService
from app.services.summary_service import SummaryService

router = APIRouter(prefix="/api/v1", tags=["summary"])


@router.post("/summarize")
async def summarize_audio(
    req: SummarizeRequest,
    auth_service: AuthService = Depends(get_auth_service),
    service: SummaryService = Depends(get_summary_service),
    ollama_runtime: OllamaRuntimeService = Depends(get_ollama_runtime_service),
    processing_lock: ProcessingLockService = Depends(get_processing_lock_service),
):
    user_id = auth_service.resolve_user(req.google_token)
    result = await processing_lock.run_with_lock(
        user_id=user_id,
        job_type="summarize",
        operation=lambda: ollama_runtime.run(
            provider=req.provider,
            operation=lambda: service.summarize(
                user_id=user_id,
                folder_name=req.folder_name,
                file_name=req.file_name,
                provider=req.provider,
                model=req.model,
                api_key=req.api_key,
            ),
        ),
    )
    return JSONResponse(status_code=200, content={"message": "Summary complete", **result})
