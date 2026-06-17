from __future__ import annotations

from datetime import datetime, timedelta, timezone

import jwt
from fastapi import HTTPException


class JWTProvider:
    def __init__(self, secret: str, algorithm: str, expires_hours: int):
        self._secret = secret
        self._algorithm = algorithm
        self._expires_hours = expires_hours

    @property
    def expires_seconds(self) -> int:
        return self._expires_hours * 3600

    def create_access_token(self, user_id: str) -> str:
        payload = {
            "sub": user_id,
            "type": "basic",
            "exp": datetime.now(timezone.utc) + timedelta(hours=self._expires_hours),
            "iat": datetime.now(timezone.utc),
        }
        return jwt.encode(payload, self._secret, algorithm=self._algorithm)

    def verify_basic_token(self, token: str) -> str:
        try:
            payload = jwt.decode(token, self._secret, algorithms=[self._algorithm])
            if payload.get("type") != "basic":
                raise ValueError("Not a basic-auth token.")
            return str(payload["sub"])
        except jwt.ExpiredSignatureError:
            raise HTTPException(status_code=401, detail="Session expired. Please sign in again.")
        except Exception:
            raise HTTPException(status_code=401, detail="Invalid authentication token.")

    def try_decode_user_id(self, token: str) -> str | None:
        try:
            payload = jwt.decode(token, self._secret, algorithms=[self._algorithm])
            if payload.get("type") == "basic":
                return str(payload["sub"])
        except Exception:
            return None
        return None
