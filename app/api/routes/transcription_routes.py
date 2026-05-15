from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, UploadFile
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from app.api.dependencies import get_auth_service, get_transcription_service
from app.schemas import RetranscribeRequest, SaveTranscriptRequest
from app.services.auth_service import AuthService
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
):
    user_id = auth_service.resolve_user(google_token)
    result = await run_in_threadpool(
        service.transcribe_upload,
        user_id=user_id,
        file=file,
        transcribe_lang=transcribe_lang,
        webhook_url=webhook_url,
        background_tasks=background_tasks,
    )
    return JSONResponse(status_code=200, content={"message": "Transcription complete", **result})


@router.post("/retranscribe")
async def retranscribe_audio(
    req: RetranscribeRequest,
    auth_service: AuthService = Depends(get_auth_service),
    service: TranscriptionService = Depends(get_transcription_service),
):
    user_id = auth_service.resolve_user(req.google_token)
    result = await run_in_threadpool(
        service.retranscribe,
        user_id=user_id,
        folder_name=req.folder_name,
        file_name=req.file_name,
        transcribe_lang=req.transcribe_lang,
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
