from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from httpx import AsyncClient, ASGITransport

from app.api.routes.auth_routes import router
from app.api.dependencies.services import get_user_auth_service
from app.core.database import AuthDatabase
from app.repositories.refresh_token_repository import RefreshTokenRepository
from app.repositories.reset_token_repository import ResetTokenRepository
from app.repositories.session_repository import SessionRepository
from app.repositories.user_repository import UserRepository
from app.services.auth_service import ModularAuthService
from app.services.email_service import EmailService
from app.services.password_service import PasswordService
from app.services.session_service import SessionService
from app.services.token_service import TokenService
from app.services.user_auth_service import UserAuthService
from app.services.username_service import UsernameService
from tests.integration.test_auth_api import CaptureEmailService
from app.providers.jwt_provider import JWTProvider


@pytest.fixture
async def delete_fixture(tmp_path: Path):
    db = AuthDatabase(str(tmp_path / "auth-test.db"))
    await db.init()

    users = UserRepository(db)
    refresh_tokens = RefreshTokenRepository(db)
    reset_tokens = ResetTokenRepository(db)
    sessions = SessionRepository(db)

    passwords = PasswordService()
    usernames = UsernameService(users)
    jwt_provider = JWTProvider(secret="test-secret", algorithm="HS256", expires_hours=24)
    token_service = TokenService(
        jwt_provider=jwt_provider,
        refresh_tokens=refresh_tokens,
        reset_tokens=reset_tokens,
        refresh_expires_days=30,
        reset_expires_minutes=60,
    )
    session_service = SessionService(sessions=sessions, refresh_tokens=refresh_tokens)

    modular_auth = ModularAuthService(
        users=users,
        passwords=passwords,
        usernames=usernames,
        tokens=token_service,
        email_service=CaptureEmailService(),
        sessions=session_service,
        username_change_cooldown_days=30,
        max_failed_logins=5,
        lockout_minutes=15,
        base_dir=str(tmp_path / "Data"),
    )
    user_auth_service = UserAuthService(modular_auth)

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_user_auth_service] = lambda: user_auth_service

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        yield {
            "client": client,
            "user_auth_service": user_auth_service,
            "users": users,
        }


@pytest.mark.asyncio
async def test_delete_account_success(delete_fixture):
    client: AsyncClient = delete_fixture["client"]

    # Register a user
    reg = await client.post(
        "/api/v1/auth/register",
        json={"name": "TestUser", "email": "testuser@example.com", "password": "Password123!"},
    )
    assert reg.status_code == 201
    token = reg.json()["token"]

    # Delete the account with correct password
    resp = await client.post(
        "/api/v1/auth/delete-account",
        json={"password": "Password123!"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert "deleted" in resp.json()["message"].lower()


@pytest.mark.asyncio
async def test_delete_account_wrong_password(delete_fixture):
    client: AsyncClient = delete_fixture["client"]

    reg = await client.post(
        "/api/v1/auth/register",
        json={"name": "TestUser2", "email": "testuser2@example.com", "password": "Password123!"},
    )
    assert reg.status_code == 201
    token = reg.json()["token"]

    resp = await client.post(
        "/api/v1/auth/delete-account",
        json={"password": "wrongpassword"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_delete_account_no_auth(delete_fixture):
    client: AsyncClient = delete_fixture["client"]

    resp = await client.post(
        "/api/v1/auth/delete-account",
        json={"password": "anypassword"},
    )
    assert resp.status_code == 401
