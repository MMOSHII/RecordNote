from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from app.core.database import AuthDatabase


class RefreshTokenRepository:
    def __init__(self, db: AuthDatabase):
        self._db = db

    async def create(
        self,
        token_hash: str,
        user_id: str,
        expires_at: float,
        *,
        session_id: Optional[str] = None,
    ) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        async with self._db.connect() as conn:
            await conn.execute(
                """
                INSERT INTO refresh_tokens (token_hash, user_id, session_id, expires_at, created_at, last_used_at, revoked_at)
                VALUES (?, ?, ?, ?, ?, NULL, NULL)
                """,
                (token_hash, user_id, session_id, expires_at, now_iso),
            )

    async def get_active_by_hash(self, token_hash: str) -> Optional[dict[str, Any]]:
        async with self._db.connect() as conn:
            row = await (
                await conn.execute(
                    """
                    SELECT token_hash, user_id, session_id, expires_at, revoked_at
                    FROM refresh_tokens
                    WHERE token_hash = ?
                    """,
                    (token_hash,),
                )
            ).fetchone()
        return dict(row) if row else None

    async def revoke_by_hash(self, token_hash: str) -> None:
        async with self._db.connect() as conn:
            await conn.execute(
                "DELETE FROM refresh_tokens WHERE token_hash = ?",
                (token_hash,),
            )

    async def revoke_all_for_user(self, user_id: str) -> None:
        async with self._db.connect() as conn:
            await conn.execute("DELETE FROM refresh_tokens WHERE user_id = ?", (user_id,))

    async def revoke_all_for_session(self, session_id: str) -> None:
        async with self._db.connect() as conn:
            await conn.execute("DELETE FROM refresh_tokens WHERE session_id = ?", (session_id,))

    async def rotate(self, old_token_hash: str, new_token_hash: str, *, new_expires_at: float) -> tuple[str, Optional[str]]:
        now_iso = datetime.now(timezone.utc).isoformat()
        async with self._db.connect() as conn:
            row = await (
                await conn.execute(
                    "SELECT user_id, session_id, expires_at FROM refresh_tokens WHERE token_hash = ?",
                    (old_token_hash,),
                )
            ).fetchone()
            if not row:
                return "", None
            if datetime.now(timezone.utc).timestamp() > float(row["expires_at"]):
                await conn.execute("DELETE FROM refresh_tokens WHERE token_hash = ?", (old_token_hash,))
                return "expired", None
            user_id = str(row["user_id"])
            session_id = row["session_id"]
            await conn.execute("DELETE FROM refresh_tokens WHERE token_hash = ?", (old_token_hash,))
            await conn.execute(
                """
                INSERT INTO refresh_tokens (token_hash, user_id, session_id, expires_at, created_at, last_used_at, revoked_at)
                VALUES (?, ?, ?, ?, ?, ?, NULL)
                """,
                (new_token_hash, user_id, session_id, new_expires_at, now_iso, now_iso),
            )
        return user_id, session_id
