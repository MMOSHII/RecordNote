from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import HTTPException

from app.core.database import AuthDatabase


class UserRepository:
    def __init__(self, db: AuthDatabase):
        self._db = db

    @staticmethod
    def _normalize_email(email: str) -> str:
        return (email or "").strip().lower()

    async def get_by_email(self, email: str) -> Optional[dict[str, Any]]:
        normalized = self._normalize_email(email)
        async with self._db.connect() as conn:
            row = await (
                await conn.execute(
                    """
                    SELECT id, name, email, username, username_normalized, username_updated_at, hashed_password,
                           failed_login_count, locked_until
                    FROM users WHERE email = ?
                    """,
                    (normalized,),
                )
            ).fetchone()
        return dict(row) if row else None

    async def get_by_id(self, user_id: str) -> Optional[dict[str, Any]]:
        async with self._db.connect() as conn:
            row = await (
                await conn.execute(
                    """
                    SELECT id, name, email, username, username_updated_at
                    FROM users WHERE id = ?
                    """,
                    (user_id,),
                )
            ).fetchone()
        return dict(row) if row else None

    async def get_by_username(self, username: str) -> Optional[dict[str, Any]]:
        normalized = (username or "").strip().lower()
        if not normalized:
            return None
        async with self._db.connect() as conn:
            row = await (
                await conn.execute(
                    """
                    SELECT id, name, email, username, username_normalized, username_updated_at, hashed_password,
                           failed_login_count, locked_until
                    FROM users WHERE username_normalized = ?
                    """,
                    (normalized,),
                )
            ).fetchone()
        return dict(row) if row else None

    async def username_exists(self, normalized_username: str, exclude_user_id: Optional[str] = None) -> bool:
        async with self._db.connect() as conn:
            if exclude_user_id:
                row = await (
                    await conn.execute(
                        "SELECT 1 FROM users WHERE username_normalized = ? AND id != ? LIMIT 1",
                        (normalized_username, exclude_user_id),
                    )
                ).fetchone()
                return row is not None
            row = await (
                await conn.execute("SELECT 1 FROM users WHERE username_normalized = ? LIMIT 1", (normalized_username,))
            ).fetchone()
            return row is not None

    async def create(
        self,
        name: str,
        email: str,
        hashed_password: str,
        username: str,
        normalized_username: str,
    ) -> dict[str, Any]:
        normalized_email = self._normalize_email(email)
        if await self.get_by_email(normalized_email):
            raise HTTPException(status_code=409, detail="An account with this email already exists.")
        user_id = f"basic_{uuid.uuid4().hex}"
        now_iso = datetime.now(timezone.utc).isoformat()
        async with self._db.connect() as conn:
            await conn.execute(
                """
                INSERT INTO users (
                    id, name, email, username, username_normalized, username_updated_at, hashed_password,
                    created_at, failed_login_count, locked_until
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, NULL)
                """,
                (
                    user_id,
                    name.strip(),
                    normalized_email,
                    username,
                    normalized_username,
                    now_iso,
                    hashed_password,
                    now_iso,
                ),
            )
        return {"id": user_id, "name": name.strip(), "email": normalized_email, "username": username}

    async def update_password(self, user_id: str, hashed_password: str) -> None:
        async with self._db.connect() as conn:
            await conn.execute("UPDATE users SET hashed_password = ?, failed_login_count = 0, locked_until = NULL WHERE id = ?", (hashed_password, user_id))

    async def update_failed_login_state(self, user_id: str, failed_count: int, locked_until: Optional[float]) -> None:
        async with self._db.connect() as conn:
            await conn.execute(
                "UPDATE users SET failed_login_count = ?, locked_until = ? WHERE id = ?",
                (failed_count, locked_until, user_id),
            )

    async def update_profile(
        self,
        user_id: str,
        *,
        email: str,
        username: str,
        normalized_username: str,
        username_updated_at: str,
    ) -> dict[str, Any]:
        async with self._db.connect() as conn:
            await conn.execute(
                """
                UPDATE users
                SET email = ?, username = ?, username_normalized = ?, username_updated_at = ?
                WHERE id = ?
                """,
                (email, username, normalized_username, username_updated_at, user_id),
            )
            row = await (
                await conn.execute(
                    "SELECT id, name, email, username, username_updated_at FROM users WHERE id = ?",
                    (user_id,),
                )
            ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="User not found.")
        return dict(row)

    async def delete_by_id(self, user_id: str) -> None:
        async with self._db.connect() as conn:
            await conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
