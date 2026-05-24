from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from app.api.dependencies import (
    get_authenticated_user_id,
    get_capability_validation_service,
    get_processing_lock_service,
)
from app.services.capability_validation_service import CapabilityValidationService
from app.services.processing_lock_service import ProcessingLockService

router = APIRouter(prefix="/api/v1", tags=["capabilities"])


@router.get("/capabilities/validate")
async def validate_capabilities(
    user_id: str = Depends(get_authenticated_user_id),
    service: CapabilityValidationService = Depends(get_capability_validation_service),
):
    payload = service.validate(user_id=user_id)
    return JSONResponse(status_code=200, content=payload)


@router.get("/processing-lock/status")
async def processing_lock_status(
    user_id: str = Depends(get_authenticated_user_id),
    service: ProcessingLockService = Depends(get_processing_lock_service),
):
    return JSONResponse(status_code=200, content=service.status(user_id=user_id))
