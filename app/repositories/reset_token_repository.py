from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from app.core.database import AuthDatabase


class ResetTokenRepository:
    def __init__(self, db: AuthDatabase):
        self._db = db

    async def create_for_user(self, user_id: str, token_hash: str, expires_at: float) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        async with self._db.connect() as conn:
            await conn.execute("DELETE FROM password_reset_tokens WHERE user_id = ?", (user_id,))
            await conn.execute(
                "INSERT INTO password_reset_tokens (token_hash, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)",
                (token_hash, user_id, expires_at, now_iso),
            )

    async def consume(self, token_hash: str) -> Optional[str]:
        async with self._db.connect() as conn:
            row = await (
                await conn.execute(
                    "SELECT user_id, expires_at FROM password_reset_tokens WHERE token_hash = ?",
                    (token_hash,),
                )
            ).fetchone()
            if not row:
                return None
            await conn.execute("DELETE FROM password_reset_tokens WHERE token_hash = ?", (token_hash,))
            if datetime.now(timezone.utc).timestamp() > float(row["expires_at"]):
                return "expired"
            return str(row["user_id"])
