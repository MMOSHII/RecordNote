from __future__ import annotations

from app.core.security import hash_password, verify_password


class PasswordService:
    def hash(self, plain: str) -> str:
        return hash_password(plain)

    def verify(self, plain: str, hashed: str) -> bool:
        return verify_password(plain, hashed)

    def validate_strength(self, password: str) -> None:
        if len(password or "") < 8:
            raise ValueError("Password must be at least 8 characters.")
