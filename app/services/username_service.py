from __future__ import annotations

from app.core.security import USERNAME_MAX_LENGTH, USERNAME_MIN_LENGTH, username_seed, validate_username
from app.repositories.user_repository import UserRepository


class UsernameService:
    def __init__(self, user_repository: UserRepository):
        self._users = user_repository

    async def ensure_unique(self, username: str, *, exclude_user_id: str | None = None) -> tuple[str, str]:
        clean, normalized = validate_username(username)
        if await self._users.username_exists(normalized, exclude_user_id=exclude_user_id):
            raise ValueError("Username is already taken.")
        return clean, normalized

    async def generate_unique(self, seed_value: str, *, exclude_user_id: str | None = None) -> str:
        base = username_seed(seed_value)
        candidate = base
        suffix = 1
        while await self._users.username_exists(candidate.lower(), exclude_user_id=exclude_user_id):
            suffix_text = str(suffix)
            max_base_length = USERNAME_MAX_LENGTH - len(suffix_text) - 1
            if max_base_length < USERNAME_MIN_LENGTH:
                max_base_length = USERNAME_MIN_LENGTH
            candidate = f"{base[:max_base_length]}_{suffix_text}"
            suffix += 1
        return candidate
