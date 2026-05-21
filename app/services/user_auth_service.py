from __future__ import annotations

from typing import Any, Dict

from app.services.auth_service import ModularAuthService


class UserAuthService:
    def __init__(self, modular_auth: ModularAuthService):
        self._auth = modular_auth

    async def register(self, payload: Dict[str, Any], *, ip_address: str = "", user_agent: str = "") -> Dict[str, Any]:
        return await self._auth.register(payload, ip_address=ip_address, user_agent=user_agent)

    async def login(self, payload: Dict[str, Any], *, ip_address: str = "", user_agent: str = "") -> Dict[str, Any]:
        return await self._auth.login(payload, ip_address=ip_address, user_agent=user_agent)

    async def refresh(self, refresh_token: str) -> Dict[str, Any]:
        return await self._auth.refresh(refresh_token)

    async def forgot_password(self, email: str) -> Dict[str, str]:
        return await self._auth.forgot_password(email)

    async def reset_password(self, token: str, new_password: str) -> Dict[str, str]:
        return await self._auth.reset_password(token, new_password)

    async def change_password(self, authorization: str, current_password: str, new_password: str) -> Dict[str, str]:
        return await self._auth.change_password(authorization, current_password, new_password)

    async def update_profile(self, authorization: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        return await self._auth.update_profile(authorization, payload)

    async def delete_account(self, authorization: str, password: str) -> Dict[str, str]:
        return await self._auth.delete_account(authorization, password)
