from __future__ import annotations

import contextlib
from datetime import datetime, timezone
from pathlib import Path
from typing import AsyncIterator

import aiosqlite

from app.core.security import hash_token


class AuthDatabase:
    def __init__(self, db_path: str):
        self._db_path = db_path

    @contextlib.asynccontextmanager
    async def connect(self) -> AsyncIterator[aiosqlite.Connection]:
        Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
        conn = await aiosqlite.connect(self._db_path)
        conn.row_factory = aiosqlite.Row
        await conn.execute("PRAGMA foreign_keys=ON")
        try:
            yield conn
            await conn.commit()
        except Exception:
            await conn.rollback()
            raise
        finally:
            await conn.close()

    async def init(self) -> None:
        async with self.connect() as conn:
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    email TEXT NOT NULL UNIQUE,
                    username TEXT,
                    username_normalized TEXT,
                    username_updated_at TEXT,
                    hashed_password TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    failed_login_count INTEGER NOT NULL DEFAULT 0,
                    locked_until REAL
                )
                """
            )
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS refresh_tokens (
                    token_hash TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    session_id TEXT,
                    expires_at REAL NOT NULL,
                    created_at TEXT NOT NULL,
                    last_used_at TEXT,
                    revoked_at TEXT
                )
                """
            )
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS password_reset_tokens (
                    token_hash TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    expires_at REAL NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS auth_sessions (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    ip_address TEXT,
                    user_agent TEXT,
                    device_info TEXT,
                    created_at TEXT NOT NULL,
                    last_used_at TEXT NOT NULL,
                    revoked_at TEXT
                )
                """
            )

            await conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email_unique ON users(email)")
            await conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username_norm_unique ON users(username_normalized)"
            )

            # Backward-compatible migrations from legacy schema
            user_columns = {row["name"] for row in await (await conn.execute("PRAGMA table_info(users)")) .fetchall()}
            if "username" not in user_columns:
                await conn.execute("ALTER TABLE users ADD COLUMN username TEXT")
            if "username_normalized" not in user_columns:
                await conn.execute("ALTER TABLE users ADD COLUMN username_normalized TEXT")
            if "username_updated_at" not in user_columns:
                await conn.execute("ALTER TABLE users ADD COLUMN username_updated_at TEXT")
            if "failed_login_count" not in user_columns:
                await conn.execute("ALTER TABLE users ADD COLUMN failed_login_count INTEGER NOT NULL DEFAULT 0")
            if "locked_until" not in user_columns:
                await conn.execute("ALTER TABLE users ADD COLUMN locked_until REAL")

            rt_columns = {row["name"] for row in await (await conn.execute("PRAGMA table_info(refresh_tokens)")) .fetchall()}
            if rt_columns and "token" in rt_columns and "token_hash" not in rt_columns:
                await conn.execute("ALTER TABLE refresh_tokens ADD COLUMN token_hash TEXT")
                rows = await (await conn.execute("SELECT token FROM refresh_tokens WHERE token_hash IS NULL")).fetchall()
                for row in rows:
                    await conn.execute(
                        "UPDATE refresh_tokens SET token_hash = ? WHERE token = ?",
                        (hash_token(row["token"]), row["token"]),
                    )
                await conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_refresh_token_hash_unique ON refresh_tokens(token_hash)")
            if rt_columns and "created_at" not in rt_columns:
                await conn.execute("ALTER TABLE refresh_tokens ADD COLUMN created_at TEXT")
                await conn.execute(
                    "UPDATE refresh_tokens SET created_at = ? WHERE created_at IS NULL",
                    (datetime.now(timezone.utc).isoformat(),),
                )
            if rt_columns and "last_used_at" not in rt_columns:
                await conn.execute("ALTER TABLE refresh_tokens ADD COLUMN last_used_at TEXT")
            if rt_columns and "revoked_at" not in rt_columns:
                await conn.execute("ALTER TABLE refresh_tokens ADD COLUMN revoked_at TEXT")
            if rt_columns and "session_id" not in rt_columns:
                await conn.execute("ALTER TABLE refresh_tokens ADD COLUMN session_id TEXT")

            reset_columns = {
                row["name"] for row in await (await conn.execute("PRAGMA table_info(password_reset_tokens)")) .fetchall()
            }
            if reset_columns and "token" in reset_columns and "token_hash" not in reset_columns:
                await conn.execute("ALTER TABLE password_reset_tokens ADD COLUMN token_hash TEXT")
                rows = await (await conn.execute("SELECT token FROM password_reset_tokens WHERE token_hash IS NULL")).fetchall()
                for row in rows:
                    await conn.execute(
                        "UPDATE password_reset_tokens SET token_hash = ? WHERE token = ?",
                        (hash_token(row["token"]), row["token"]),
                    )
                await conn.execute(
                    "CREATE UNIQUE INDEX IF NOT EXISTS idx_reset_token_hash_unique ON password_reset_tokens(token_hash)"
                )
            if reset_columns and "created_at" not in reset_columns:
                await conn.execute("ALTER TABLE password_reset_tokens ADD COLUMN created_at TEXT")
                await conn.execute(
                    "UPDATE password_reset_tokens SET created_at = ? WHERE created_at IS NULL",
                    (datetime.now(timezone.utc).isoformat(),),
                )
