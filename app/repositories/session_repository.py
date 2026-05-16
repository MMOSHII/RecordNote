from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from app.core.database import AuthDatabase


class SessionRepository:
    def __init__(self, db: AuthDatabase):
        self._db = db

    async def create(self, user_id: str, *, ip_address: str = "", user_agent: str = "", device_info: str = "") -> dict[str, Any]:
        session_id = f"sess_{uuid.uuid4().hex}"
        now_iso = datetime.now(timezone.utc).isoformat()
        async with self._db.connect() as conn:
            await conn.execute(
                """
                INSERT INTO auth_sessions (id, user_id, ip_address, user_agent, device_info, created_at, last_used_at, revoked_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, NULL)
                """,
                (session_id, user_id, ip_address, user_agent, device_info, now_iso, now_iso),
            )
        return {
            "id": session_id,
            "user_id": user_id,
            "ip_address": ip_address,
            "user_agent": user_agent,
            "device_info": device_info,
            "created_at": now_iso,
            "last_used_at": now_iso,
            "revoked_at": None,
        }

    async def touch(self, session_id: str) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        async with self._db.connect() as conn:
            await conn.execute("UPDATE auth_sessions SET last_used_at = ? WHERE id = ? AND revoked_at IS NULL", (now_iso, session_id))

    async def list_active(self, user_id: str) -> list[dict[str, Any]]:
        async with self._db.connect() as conn:
            rows = await (
                await conn.execute(
                    """
                    SELECT id, user_id, ip_address, user_agent, device_info, created_at, last_used_at, revoked_at
                    FROM auth_sessions
                    WHERE user_id = ? AND revoked_at IS NULL
                    ORDER BY created_at DESC
                    """,
                    (user_id,),
                )
            ).fetchall()
        return [dict(row) for row in rows]

    async def revoke(self, session_id: str) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        async with self._db.connect() as conn:
            await conn.execute("UPDATE auth_sessions SET revoked_at = ? WHERE id = ?", (now_iso, session_id))

    async def revoke_all_for_user(self, user_id: str) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        async with self._db.connect() as conn:
            await conn.execute("UPDATE auth_sessions SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL", (now_iso, user_id))
