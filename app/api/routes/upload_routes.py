from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, UploadFile
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from app.api.dependencies import get_authenticated_user_id, get_processing_lock_service, get_upload_service
from app.schemas import ChunkedUploadCompleteRequest, ChunkedUploadInitRequest
from app.services.processing_lock_service import ProcessingLockService
from app.services.upload_service import UploadService

router = APIRouter(prefix="/api/v1/upload", tags=["upload"])


@router.post("/init")
async def upload_init(
    req: ChunkedUploadInitRequest,
    user_id: str = Depends(get_authenticated_user_id),
    service: UploadService = Depends(get_upload_service),
):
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
    upload_id: str = Form(...),
    chunk_index: int = Form(...),
    user_id: str = Depends(get_authenticated_user_id),
    service: UploadService = Depends(get_upload_service),
):
    result = await run_in_threadpool(service.save_chunk, user_id=user_id, upload_id=upload_id, chunk_index=chunk_index, chunk_file=file.file)
    return JSONResponse(status_code=200, content=result)


@router.get("/status/{upload_id}")
async def upload_status(
    upload_id: str,
    user_id: str = Depends(get_authenticated_user_id),
    service: UploadService = Depends(get_upload_service),
):
    return JSONResponse(
        status_code=200,
        content=await run_in_threadpool(service.get_status, user_id=user_id, upload_id=upload_id),
    )


@router.post("/complete")
async def upload_complete(
    req: ChunkedUploadCompleteRequest,
    background_tasks: BackgroundTasks,
    user_id: str = Depends(get_authenticated_user_id),
    service: UploadService = Depends(get_upload_service),
    processing_lock: ProcessingLockService = Depends(get_processing_lock_service),
):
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
