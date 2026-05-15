from __future__ import annotations

import hashlib
import re
import secrets
from passlib.context import CryptContext
from fastapi import HTTPException

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

USERNAME_MIN_LENGTH = 3
USERNAME_MAX_LENGTH = 30
USERNAME_REGEX = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9._-]{1,28}[A-Za-z0-9])?$")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def generate_token_urlsafe(length: int) -> str:
    return secrets.token_urlsafe(length)


def validate_username(username: str) -> tuple[str, str]:
    clean = (username or "").strip()
    if not (USERNAME_MIN_LENGTH <= len(clean) <= USERNAME_MAX_LENGTH):
        raise HTTPException(
            status_code=400,
            detail=f"Username must be {USERNAME_MIN_LENGTH}-{USERNAME_MAX_LENGTH} characters.",
        )
    if not USERNAME_REGEX.fullmatch(clean):
        raise HTTPException(
            status_code=400,
            detail="Username may only contain letters, numbers, dots, underscores, and hyphens, and must start/end with a letter or number.",
        )
    return clean, clean.lower()


def username_seed(value: str) -> str:
    normalized = "".join(ch.lower() if (ch.isalnum() or ch in "._-") else "_" for ch in value.strip())
    normalized = re.sub(r"_+", "_", normalized).strip("_.-")
    if len(normalized) < USERNAME_MIN_LENGTH:
        normalized = "user"
    if not normalized or not normalized[0].isalnum():
        normalized = f"user_{normalized}" if normalized else "user"
    normalized = normalized[:USERNAME_MAX_LENGTH]
    while normalized and not normalized[-1].isalnum():
        normalized = normalized[:-1]
    return normalized or "user"
