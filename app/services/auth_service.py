from __future__ import annotations

import hmac
import os
from typing import Dict, Optional

from fastapi import HTTPException

import auth
from app.core.config import RuntimeConfigService


class AuthService:
    def __init__(self, config_service: RuntimeConfigService):
        self._config_service = config_service
        self._api_token_map: Dict[str, str] = {}

    @staticmethod
    def parse_api_tokens(env_val: Optional[str]) -> Dict[str, str]:
        if not env_val:
            return {}
        result: Dict[str, str] = {}
        for entry in env_val.split(","):
            entry = entry.strip()
            if not entry:
                continue
            if ":" in entry:
                token_part, _, uid_part = entry.partition(":")
                token_part = token_part.strip()
                uid_part = uid_part.strip()
            else:
                token_part = entry
                uid_part = ""
            if token_part:
                result[token_part] = uid_part or "api_user"
        return result

    def refresh_runtime(self) -> None:
        settings = self._config_service.snapshot()
        self._api_token_map = self.parse_api_tokens(settings.api_tokens)

    def configured_api_token_count(self) -> int:
        return len(self._api_token_map)

    def check_api_token(self, token: str) -> Optional[str]:
        for configured_token, user_id in self._api_token_map.items():
            if hmac.compare_digest(token, configured_token):
                return user_id
        return None

    def resolve_user(self, token: str) -> str:
        api_user_id = self.check_api_token(token)
        if api_user_id is not None:
            safe_id = os.path.basename(api_user_id.strip())
            if not safe_id:
                raise HTTPException(status_code=500, detail="Invalid API token user_id configuration.")
            return safe_id
        try:
            raw_id = auth.resolve_user_id(token, google_client_id=self._config_service.snapshot().google_client_id)
        except Exception:
            raise HTTPException(status_code=401, detail="Invalid or expired token.")
        safe_id = os.path.basename(raw_id.strip())
        if not safe_id:
            raise HTTPException(status_code=401, detail="Invalid user identity.")
        return safe_id

    def resolve_user_from_auth(self, google_token: Optional[str] = None, authorization: Optional[str] = None) -> str:
        bearer_token = ""
        if authorization and authorization.startswith("Bearer "):
            bearer_token = authorization[7:].strip()
        token = bearer_token or (google_token or "").strip()
        if not token:
            raise HTTPException(status_code=401, detail="Authentication required.")
        return self.resolve_user(token)
