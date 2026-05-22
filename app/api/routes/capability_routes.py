from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Header
from fastapi.responses import JSONResponse

from app.api.dependencies import (
    get_auth_service,
    get_capability_validation_service,
    get_processing_lock_service,
)
from app.services.auth_service import AuthService
from app.services.capability_validation_service import CapabilityValidationService
from app.services.processing_lock_service import ProcessingLockService

router = APIRouter(prefix="/api/v1", tags=["capabilities"])


@router.get("/capabilities/validate")
async def validate_capabilities(
    google_token: Optional[str] = None,
    authorization: Optional[str] = Header(None),
    auth_service: AuthService = Depends(get_auth_service),
    service: CapabilityValidationService = Depends(get_capability_validation_service),
):
    user_id = auth_service.resolve_user_from_auth(google_token=google_token, authorization=authorization)
    payload = service.validate(user_id=user_id)
    return JSONResponse(status_code=200, content=payload)


@router.get("/processing-lock/status")
async def processing_lock_status(
    google_token: Optional[str] = None,
    authorization: Optional[str] = Header(None),
    auth_service: AuthService = Depends(get_auth_service),
    service: ProcessingLockService = Depends(get_processing_lock_service),
):
    user_id = auth_service.resolve_user_from_auth(google_token=google_token, authorization=authorization)
    return JSONResponse(status_code=200, content=service.status(user_id=user_id))

