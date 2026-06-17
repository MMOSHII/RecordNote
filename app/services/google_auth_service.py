from __future__ import annotations

from fastapi import HTTPException

from app.providers.google_provider import GoogleProvider
from app.providers.jwt_provider import JWTProvider


class GoogleAuthService:
    def __init__(self, jwt_provider: JWTProvider, google_provider: GoogleProvider):
        self._jwt_provider = jwt_provider
        self._google_provider = google_provider

    def resolve_user_id(self, token: str, google_client_id: str | None = None) -> str:
        user_id = self._jwt_provider.try_decode_user_id(token)
        if user_id:
            return user_id
        if google_client_id:
            try:
                return self._google_provider.verify_oauth_token(token, google_client_id)
            except Exception:
                pass
        raise HTTPException(status_code=401, detail="Invalid or expired authentication token.")
