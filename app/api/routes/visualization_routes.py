from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from app.api.dependencies import get_auth_service, get_processing_lock_service, get_visualization_service
from app.schemas import VisualizeRequest
from app.services.auth_service import AuthService
from app.services.processing_lock_service import ProcessingLockService
from app.services.visualization_service import VisualizationService

router = APIRouter(prefix="/api/v1", tags=["visualization"])


@router.post("/visualize")
async def visualize_audio(
    req: VisualizeRequest,
    auth_service: AuthService = Depends(get_auth_service),
    service: VisualizationService = Depends(get_visualization_service),
    processing_lock: ProcessingLockService = Depends(get_processing_lock_service),
):
    user_id = auth_service.resolve_user(req.google_token)
    result = await processing_lock.run_with_lock(
        user_id=user_id,
        job_type="visualization",
        operation=lambda: run_in_threadpool(
            service.visualize,
            user_id=user_id,
            folder_name=req.folder_name,
            file_name=req.file_name,
        ),
    )
    return JSONResponse(status_code=200, content={"message": "Visualization complete", **result})
