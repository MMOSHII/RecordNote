from __future__ import annotations

from fastapi import Depends, Header

from app.api.dependencies.services import get_auth_service
from app.services.auth_service import AuthService


def get_authenticated_user_id(
    authorization: str | None = Header(None),
    auth_service: AuthService = Depends(get_auth_service),
) -> str:
    return auth_service.resolve_user_from_auth(authorization=authorization)
