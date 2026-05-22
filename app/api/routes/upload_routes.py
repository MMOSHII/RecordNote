from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Header, UploadFile
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from app.api.dependencies import get_auth_service, get_processing_lock_service, get_upload_service
from app.schemas import ChunkedUploadCompleteRequest, ChunkedUploadInitRequest
from app.services.auth_service import AuthService
from app.services.processing_lock_service import ProcessingLockService
from app.services.upload_service import UploadService

router = APIRouter(prefix="/api/v1/upload", tags=["upload"])


@router.post("/init")
async def upload_init(
    req: ChunkedUploadInitRequest,
    auth_service: AuthService = Depends(get_auth_service),
    service: UploadService = Depends(get_upload_service),
):
    user_id = auth_service.resolve_user(req.google_token)
    result = await run_in_threadpool(
        service.init_session,
        user_id=user_id,
        filename=req.filename,
        total_chunks=req.total_chunks,
        file_size=req.file_size,
        transcribe_lang=req.transcribe_lang,
    )
    return JSONResponse(status_code=200, content=result)


@router.post("/chunk")
async def upload_chunk(
    file: UploadFile = File(...),
    google_token: str = Form(...),
    upload_id: str = Form(...),
    chunk_index: int = Form(...),
    auth_service: AuthService = Depends(get_auth_service),
    service: UploadService = Depends(get_upload_service),
):
    user_id = auth_service.resolve_user(google_token)
    result = await run_in_threadpool(service.save_chunk, user_id=user_id, upload_id=upload_id, chunk_index=chunk_index, chunk_file=file.file)
    return JSONResponse(status_code=200, content=result)


@router.get("/status/{upload_id}")
async def upload_status(
    upload_id: str,
    google_token: Optional[str] = None,
    authorization: Optional[str] = Header(None),
    auth_service: AuthService = Depends(get_auth_service),
    service: UploadService = Depends(get_upload_service),
):
    user_id = auth_service.resolve_user_from_auth(google_token=google_token, authorization=authorization)
    return JSONResponse(
        status_code=200,
        content=await run_in_threadpool(service.get_status, user_id=user_id, upload_id=upload_id),
    )


@router.post("/complete")
async def upload_complete(
    req: ChunkedUploadCompleteRequest,
    background_tasks: BackgroundTasks,
    auth_service: AuthService = Depends(get_auth_service),
    service: UploadService = Depends(get_upload_service),
    processing_lock: ProcessingLockService = Depends(get_processing_lock_service),
):
    user_id = auth_service.resolve_user(req.google_token)
    result = await processing_lock.run_with_lock(
        user_id=user_id,
        job_type="transcribe",
        operation=lambda: run_in_threadpool(
            service.complete,
            user_id=user_id,
            upload_id=req.upload_id,
            transcribe_lang=req.transcribe_lang,
            webhook_url=req.webhook_url,
            background_tasks=background_tasks,
        ),
    )
    return JSONResponse(status_code=200, content=result)
