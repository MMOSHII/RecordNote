from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, UploadFile
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from app.api.dependencies import (
    get_ai_pipeline_orchestrator_service,
    get_auth_service,
    get_processing_lock_service,
    get_transcription_service,
)
from app.schemas import ParallelPipelineRequest, RetranscribeRequest, SaveTranscriptRequest
from app.services.ai_pipeline_orchestrator_service import AIPipelineOrchestratorService
from app.services.auth_service import AuthService
from app.services.processing_lock_service import ProcessingLockService
from app.services.transcription_service import TranscriptionService

router = APIRouter(prefix="/api/v1", tags=["transcription"])


@router.post("/transcribe")
async def transcribe_audio(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    google_token: str = Form(...),
    transcribe_lang: str = Form(None),
    webhook_url: Optional[str] = Form(None),
    auth_service: AuthService = Depends(get_auth_service),
    service: TranscriptionService = Depends(get_transcription_service),
    processing_lock: ProcessingLockService = Depends(get_processing_lock_service),
):
    user_id = auth_service.resolve_user(google_token)
    result = await processing_lock.run_with_lock(
        user_id=user_id,
        job_type="transcribe",
        operation=lambda: run_in_threadpool(
            service.transcribe_upload,
            user_id=user_id,
            file=file,
            transcribe_lang=transcribe_lang,
            webhook_url=webhook_url,
            background_tasks=background_tasks,
        ),
    )
    return JSONResponse(status_code=200, content={"message": "Transcription complete", **result})


@router.post("/retranscribe")
async def retranscribe_audio(
    req: RetranscribeRequest,
    auth_service: AuthService = Depends(get_auth_service),
    service: TranscriptionService = Depends(get_transcription_service),
    processing_lock: ProcessingLockService = Depends(get_processing_lock_service),
):
    user_id = auth_service.resolve_user(req.google_token)
    result = await processing_lock.run_with_lock(
        user_id=user_id,
        job_type="transcribe",
        operation=lambda: run_in_threadpool(
            service.retranscribe,
            user_id=user_id,
            folder_name=req.folder_name,
            file_name=req.file_name,
            transcribe_lang=req.transcribe_lang,
        ),
    )
    return JSONResponse(status_code=200, content={"message": "Re-transcription complete", **result})


@router.post("/transcript/save")
async def save_transcript(
    req: SaveTranscriptRequest,
    auth_service: AuthService = Depends(get_auth_service),
    service: TranscriptionService = Depends(get_transcription_service),
):
    user_id = auth_service.resolve_user(req.google_token)
    result = await run_in_threadpool(
        service.save_transcript,
        user_id=user_id,
        folder_name=req.folder_name,
        file_name=req.file_name,
        transcript_data=req.transcript_data,
    )
    return JSONResponse(status_code=200, content={"message": "Transcript saved", **result})


@router.post("/pipeline/parallel")
async def run_parallel_pipeline(
    req: ParallelPipelineRequest,
    auth_service: AuthService = Depends(get_auth_service),
    service: AIPipelineOrchestratorService = Depends(get_ai_pipeline_orchestrator_service),
    processing_lock: ProcessingLockService = Depends(get_processing_lock_service),
):
    user_id = auth_service.resolve_user(req.google_token)
    result = await processing_lock.run_with_lock(
        user_id=user_id,
        job_type="pipeline_parallel",
        operation=lambda: service.enqueue_and_wait(
            user_id=user_id,
            folder_name=req.folder_name,
            file_name=req.file_name,
            provider=req.provider,
            model=req.model,
            api_key=req.api_key,
            flashcard_count=req.flashcard_count,
            run_summary=req.run_summary,
            run_flashcards=req.run_flashcards,
            run_visualization=req.run_visualization,
            fail_fast=req.fail_fast,
            timeout_seconds=req.timeout_seconds,
        ),
    )
    return JSONResponse(status_code=200, content=result)


@router.get("/pipeline/parallel/status")
async def get_parallel_pipeline_status(
    google_token: str,
    auth_service: AuthService = Depends(get_auth_service),
    service: AIPipelineOrchestratorService = Depends(get_ai_pipeline_orchestrator_service),
):
    auth_service.resolve_user(google_token)
    return JSONResponse(status_code=200, content=await service.status())
