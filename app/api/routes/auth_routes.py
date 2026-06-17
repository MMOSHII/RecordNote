from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, Body, Depends, Header, Request
from fastapi.responses import JSONResponse

from app.api.dependencies import get_user_auth_service
from app.schemas import (
    ChangePasswordRequest,
    DeleteAccountRequest,
    ForgotPasswordRequest,
    RefreshRequest,
    ResetPasswordRequest,
)
from app.services.user_auth_service import UserAuthService

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@router.post("/register", status_code=201)
async def register(
    request: Request,
    req: Dict[str, Any] = Body(...),
    service: UserAuthService = Depends(get_user_auth_service),
):
    return JSONResponse(
        status_code=201,
        content=await service.register(
            req,
            ip_address=(request.client.host if request.client else ""),
            user_agent=request.headers.get("User-Agent", ""),
        ),
    )


@router.post("/login")
async def login(
    request: Request,
    req: Dict[str, Any] = Body(...),
    service: UserAuthService = Depends(get_user_auth_service),
):
    return JSONResponse(
        status_code=200,
        content=await service.login(
            req,
            ip_address=(request.client.host if request.client else ""),
            user_agent=request.headers.get("User-Agent", ""),
        ),
    )


@router.post("/refresh")
async def refresh_token(req: RefreshRequest, service: UserAuthService = Depends(get_user_auth_service)):
    return JSONResponse(status_code=200, content=await service.refresh(req.refresh_token))


@router.post("/forgot-password", status_code=200)
async def forgot_password(
    req: ForgotPasswordRequest,
    service: UserAuthService = Depends(get_user_auth_service),
):
    return JSONResponse(status_code=200, content=await service.forgot_password(str(req.email)))


@router.post("/reset-password", status_code=200)
async def reset_password(
    req: ResetPasswordRequest,
    service: UserAuthService = Depends(get_user_auth_service),
):
    return JSONResponse(status_code=200, content=await service.reset_password(req.token, req.new_password))


@router.post("/change-password", status_code=200)
async def change_password(
    req: ChangePasswordRequest,
    authorization: Optional[str] = Header(None),
    service: UserAuthService = Depends(get_user_auth_service),
):
    return JSONResponse(
        status_code=200,
        content=await service.change_password(
            authorization=authorization or "",
            current_password=req.current_password,
            new_password=req.new_password,
        ),
    )


@router.patch("/profile", status_code=200)
async def update_profile(
    req: Dict[str, Any] = Body(...),
    authorization: Optional[str] = Header(None),
    service: UserAuthService = Depends(get_user_auth_service),
):
    return JSONResponse(status_code=200, content=await service.update_profile(authorization or "", req))


@router.post("/delete-account", status_code=200)
async def delete_account(
    req: DeleteAccountRequest,
    authorization: Optional[str] = Header(None),
    service: UserAuthService = Depends(get_user_auth_service),
):
    return JSONResponse(status_code=200, content=await service.delete_account(authorization or "", req.password))
