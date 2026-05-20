from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Header, Query
from fastapi.responses import FileResponse, JSONResponse
from starlette.concurrency import run_in_threadpool

from app.api.dependencies import get_auth_service, get_estimate_service, get_history_service
from app.core.constants import ALL_ESTIMATE_STEPS, FileType
from app.schemas import DeleteJobsRequest, RenameTitleRequest
from app.services.auth_service import AuthService
from app.services.estimate_service import EstimateService
from app.services.history_service import HistoryService

router = APIRouter(prefix="/api/v1", tags=["history"])


@router.get("/health")
async def health():
    return {"status": "ok"}


@router.get("/estimate")
async def estimate_processing(
    audio_duration_seconds: float,
    google_token: Optional[str] = None,
    steps: str = "transcribe,summarize,visualize,translate",
    provider: str = "ollama",
    authorization: Optional[str] = Header(None),
    auth_service: AuthService = Depends(get_auth_service),
    estimate_service: EstimateService = Depends(get_estimate_service),
):
    auth_service.resolve_user_from_auth(google_token=google_token, authorization=authorization)
    if audio_duration_seconds <= 0:
        from fastapi import HTTPException

        raise HTTPException(status_code=400, detail="audio_duration_seconds must be positive.")
    requested = [step.strip().lower() for step in steps.split(",") if step.strip()]
    invalid = [step for step in requested if step not in ALL_ESTIMATE_STEPS]
    if invalid:
        from fastapi import HTTPException

        raise HTTPException(status_code=400, detail=f"Unknown step(s): {invalid}. Allowed: {ALL_ESTIMATE_STEPS}")
    if not requested:
        from fastapi import HTTPException

        raise HTTPException(status_code=400, detail="steps must not be empty.")
    audio_duration_min = audio_duration_seconds / 60.0
    step_estimates = {}
    total_seconds = 0.0
    for step in requested:
        estimate = estimate_service.estimate_step_seconds(step, audio_duration_min, provider)
        step_estimates[step] = {
            "estimate_seconds": round(estimate, 1),
            "estimate_human": estimate_service.format_duration(estimate),
        }
        total_seconds += estimate
    return JSONResponse(
        status_code=200,
        content={
            "audio_duration_seconds": audio_duration_seconds,
            "provider": provider,
            "steps": step_estimates,
            "total_estimate_seconds": round(total_seconds, 1),
            "total_estimate_human": estimate_service.format_duration(total_seconds),
        },
    )


@router.post("/history/delete")
async def delete_jobs(
    req: DeleteJobsRequest,
    auth_service: AuthService = Depends(get_auth_service),
    service: HistoryService = Depends(get_history_service),
):
    user_id = auth_service.resolve_user(req.google_token)
    result = await run_in_threadpool(service.delete_jobs, user_id=user_id, folder_names=req.folder_names)
    return JSONResponse(status_code=200, content=result)


@router.get("/history")
async def history(
    google_token: Optional[str] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    authorization: Optional[str] = Header(None),
    auth_service: AuthService = Depends(get_auth_service),
    service: HistoryService = Depends(get_history_service),
):
    user_id = auth_service.resolve_user_from_auth(google_token=google_token, authorization=authorization)
    return JSONResponse(
        status_code=200,
        content=await run_in_threadpool(service.list_history, user_id=user_id, page=page, page_size=page_size),
    )


@router.get("/job/{folder_name}")
async def job_details(
    folder_name: str,
    google_token: Optional[str] = None,
    authorization: Optional[str] = Header(None),
    auth_service: AuthService = Depends(get_auth_service),
    service: HistoryService = Depends(get_history_service),
):
    user_id = auth_service.resolve_user_from_auth(google_token=google_token, authorization=authorization)
    return JSONResponse(
        status_code=200,
        content=await run_in_threadpool(service.get_job, user_id=user_id, folder_name=folder_name),
    )


@router.get("/download/{folder_name}/{file_type}")
async def download(
    folder_name: str,
    file_type: FileType,
    google_token: Optional[str] = None,
    lang_pair: Optional[str] = None,
    authorization: Optional[str] = Header(None),
    auth_service: AuthService = Depends(get_auth_service),
    service: HistoryService = Depends(get_history_service),
):
    user_id = auth_service.resolve_user_from_auth(google_token=google_token, authorization=authorization)
    resolved = await run_in_threadpool(
        service.resolve_download,
        user_id=user_id,
        folder_name=folder_name,
        file_type=file_type,
        lang_pair=lang_pair,
    )
    return FileResponse(resolved["file_path"], filename=resolved["filename"])


@router.patch("/history/{history_id}/rename")
async def rename_history(
    history_id: str,
    req: RenameTitleRequest,
    google_token: Optional[str] = None,
    authorization: Optional[str] = Header(None),
    auth_service: AuthService = Depends(get_auth_service),
    service: HistoryService = Depends(get_history_service),
):
    user_id = auth_service.resolve_user_from_auth(google_token=google_token, authorization=authorization)
    payload = await run_in_threadpool(service.rename_history, user_id=user_id, history_id=history_id, title=req.title)
    return JSONResponse(status_code=200, content=payload)
