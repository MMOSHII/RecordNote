from __future__ import annotations

from app.repositories.refresh_token_repository import RefreshTokenRepository
from app.repositories.session_repository import SessionRepository


class SessionService:
    def __init__(self, sessions: SessionRepository, refresh_tokens: RefreshTokenRepository):
        self._sessions = sessions
        self._refresh_tokens = refresh_tokens

    async def create_session(self, user_id: str, *, ip_address: str = "", user_agent: str = "", device_info: str = "") -> dict:
        return await self._sessions.create(user_id, ip_address=ip_address, user_agent=user_agent, device_info=device_info)

    async def touch_session(self, session_id: str | None) -> None:
        if session_id:
            await self._sessions.touch(session_id)

    async def revoke_session(self, session_id: str) -> None:
        await self._sessions.revoke(session_id)
        await self._refresh_tokens.revoke_all_for_session(session_id)

    async def revoke_all_user_sessions(self, user_id: str) -> None:
        await self._sessions.revoke_all_for_user(user_id)
        await self._refresh_tokens.revoke_all_for_user(user_id)

    async def list_active_sessions(self, user_id: str) -> list[dict]:
        return await self._sessions.list_active(user_id)
