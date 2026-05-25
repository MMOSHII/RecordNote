"""Backward-compatible auth facade delegating to modular app auth components."""

from __future__ import annotations

import os
from typing import Optional

from dotenv import load_dotenv
from fastapi import HTTPException

from app.core.database import AuthDatabase
from app.providers.google_provider import GoogleProvider
from app.providers.jwt_provider import JWTProvider
from app.services.google_auth_service import GoogleAuthService

load_dotenv()

DB_PATH: str = os.getenv("AUTH_DB_PATH", "auth.db")
JWT_SECRET: str = os.getenv("JWT_SECRET", "")
JWT_ALGORITHM: str = os.getenv("JWT_ALGORITHM", "HS256")
JWT_EXPIRES_HOURS: int = int(os.getenv("JWT_EXPIRES_HOURS", str(30 * 24)))
JWT_EXPIRES_SECONDS: int = JWT_EXPIRES_HOURS * 3600


async def init_db() -> None:
    _check_jwt_secret()
    db = AuthDatabase(DB_PATH)
    await db.init()


def _check_jwt_secret() -> None:
    if not JWT_SECRET:
        raise RuntimeError(
            "JWT_SECRET is not configured. Set a strong random value in your .env file before starting the server."
        )


def _jwt_provider() -> JWTProvider:
    return JWTProvider(secret=JWT_SECRET, algorithm=JWT_ALGORITHM, expires_hours=JWT_EXPIRES_HOURS)


def create_access_token(user_id: str) -> str:
    return _jwt_provider().create_access_token(user_id)


def verify_basic_token(token: str) -> str:
    return _jwt_provider().verify_basic_token(token)


def resolve_user_id(token: str, google_client_id: Optional[str] = None) -> str:
    service = GoogleAuthService(jwt_provider=_jwt_provider(), google_provider=GoogleProvider())
    try:
        return service.resolve_user_id(token, google_client_id=google_client_id)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid or expired authentication token.")
