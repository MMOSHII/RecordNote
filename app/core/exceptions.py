from __future__ import annotations

from fastapi import HTTPException


class AuthException(HTTPException):
    def __init__(self, status_code: int, detail: str):
        super().__init__(status_code=status_code, detail=detail)
