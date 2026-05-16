from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import HTTPException

from app.core.security import generate_token_urlsafe, hash_token
from app.providers.jwt_provider import JWTProvider
from app.repositories.refresh_token_repository import RefreshTokenRepository
from app.repositories.reset_token_repository import ResetTokenRepository


class TokenService:
    def __init__(
        self,
        *,
        jwt_provider: JWTProvider,
        refresh_tokens: RefreshTokenRepository,
        reset_tokens: ResetTokenRepository,
        refresh_expires_days: int,
        reset_expires_minutes: int,
    ):
        self._jwt = jwt_provider
        self._refresh_tokens = refresh_tokens
        self._reset_tokens = reset_tokens
        self._refresh_expires_days = refresh_expires_days
        self._reset_expires_minutes = reset_expires_minutes

    @property
    def access_expires_seconds(self) -> int:
        return self._jwt.expires_seconds

    def issue_access_token(self, user_id: str) -> str:
        return self._jwt.create_access_token(user_id)

    def verify_access_token(self, token: str) -> str:
        return self._jwt.verify_basic_token(token)

    async def issue_refresh_token(self, user_id: str, *, session_id: str | None = None) -> str:
        token = generate_token_urlsafe(48)
        token_hash = hash_token(token)
        expires_at = (datetime.now(timezone.utc) + timedelta(days=self._refresh_expires_days)).timestamp()
        await self._refresh_tokens.create(token_hash, user_id, expires_at, session_id=session_id)
        return token

    async def rotate_refresh_token(self, old_token: str) -> tuple[str, str, str | None]:
        new_token = generate_token_urlsafe(48)
        old_hash = hash_token(old_token)
        new_hash = hash_token(new_token)
        new_expires_at = (datetime.now(timezone.utc) + timedelta(days=self._refresh_expires_days)).timestamp()
        user_id, session_id = await self._refresh_tokens.rotate(old_hash, new_hash, new_expires_at=new_expires_at)
        if not user_id:
            raise HTTPException(status_code=401, detail="Invalid or already used refresh token.")
        if user_id == "expired":
            raise HTTPException(status_code=401, detail="Refresh token expired. Please sign in again.")
        access = self.issue_access_token(user_id)
        return access, new_token, session_id

    async def revoke_refresh_token(self, token: str) -> None:
        await self._refresh_tokens.revoke_by_hash(hash_token(token))

    async def issue_reset_token(self, user_id: str) -> str:
        token = generate_token_urlsafe(32)
        token_hash = hash_token(token)
        expires_at = (datetime.now(timezone.utc) + timedelta(minutes=self._reset_expires_minutes)).timestamp()
        await self._reset_tokens.create_for_user(user_id, token_hash, expires_at)
        return token

    async def consume_reset_token(self, token: str) -> str:
        result = await self._reset_tokens.consume(hash_token(token))
        if result is None:
            raise HTTPException(status_code=400, detail="Invalid or already used password reset link.")
        if result == "expired":
            raise HTTPException(status_code=400, detail="Password reset link has expired. Please request a new one.")
        return result
