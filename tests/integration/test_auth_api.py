from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.api.dependencies import get_user_auth_service
from app.api.routes.auth_routes import router
from app.core.database import AuthDatabase
from app.providers.jwt_provider import JWTProvider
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


class CaptureEmailService(EmailService):
    def __init__(self):
        super().__init__(
            smtp_host="",
            smtp_port=587,
            smtp_user="",
            smtp_pass="",
            smtp_from="noreply@example.com",
            app_base_url="http://localhost:5173",
            reset_token_expires_minutes=60,
            logger=__import__("logging").getLogger(__name__),
        )
        self.sent: list[tuple[str, str]] = []

    async def send_password_reset(self, email: str, reset_token: str) -> None:  # type: ignore[override]
        self.sent.append((email, reset_token))


@pytest.fixture
async def auth_fixture(tmp_path: Path):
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
    email_service = CaptureEmailService()

    modular_auth = ModularAuthService(
        users=users,
        passwords=passwords,
        usernames=usernames,
        tokens=token_service,
        email_service=email_service,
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
            "users": users,
            "tokens": token_service,
            "email": email_service,
        }


@pytest.mark.asyncio
async def test_auth_endpoints_full_flow(auth_fixture):
    client: AsyncClient = auth_fixture["client"]
    users: UserRepository = auth_fixture["users"]

    register = await client.post(
        "/api/v1/auth/register",
        json={"name": "Alice", "email": "alice@example.com", "password": "password123"},
    )
    assert register.status_code == 201
    register_payload = register.json()
    assert set(register_payload.keys()) == {"token", "refresh_token", "expires_in", "user"}
    assert register_payload["user"]["email"] == "alice@example.com"

    login = await client.post(
        "/api/v1/auth/login",
        json={"identifier": "alice@example.com", "password": "password123"},
    )
    assert login.status_code == 200
    login_payload = login.json()
    assert "token" in login_payload
    assert "refresh_token" in login_payload

    refresh = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": register_payload["refresh_token"]},
    )
    assert refresh.status_code == 200
    refresh_payload = refresh.json()
    assert "token" in refresh_payload
    assert "refresh_token" in refresh_payload

    forgot = await client.post("/api/v1/auth/forgot-password", json={"email": "alice@example.com"})
    assert forgot.status_code == 200
    assert forgot.json() == {"message": "If that email is registered, a reset link has been sent."}

    user = await users.get_by_email("alice@example.com")
    assert user is not None

    reset_token = await auth_fixture["tokens"].issue_reset_token(user["id"])
    reset = await client.post(
        "/api/v1/auth/reset-password",
        json={"token": reset_token, "new_password": "newpassword123"},
    )
    assert reset.status_code == 200
    assert reset.json() == {"message": "Password updated successfully."}

    relogin = await client.post(
        "/api/v1/auth/login",
        json={"identifier": "alice@example.com", "password": "newpassword123"},
    )
    assert relogin.status_code == 200
    auth_header = {"Authorization": f"Bearer {relogin.json()['token']}"}

    change = await client.post(
        "/api/v1/auth/change-password",
        json={"current_password": "newpassword123", "new_password": "anotherpass123"},
        headers=auth_header,
    )
    assert change.status_code == 200
    assert change.json() == {"message": "Password changed successfully."}

    relogin2 = await client.post(
        "/api/v1/auth/login",
        json={"identifier": "alice@example.com", "password": "anotherpass123"},
    )
    assert relogin2.status_code == 200

    profile = await client.patch(
        "/api/v1/auth/profile",
        json={"email": "alice.updated@example.com"},
        headers={"Authorization": f"Bearer {relogin2.json()['token']}"},
    )
    assert profile.status_code == 200
    profile_payload = profile.json()
    assert profile_payload["message"] == "Profile updated successfully."
    assert profile_payload["user"]["email"] == "alice.updated@example.com"


@pytest.mark.asyncio
async def test_refresh_token_rotation_rejects_reuse(auth_fixture):
    client: AsyncClient = auth_fixture["client"]

    register = await client.post(
        "/api/v1/auth/register",
        json={"name": "Bob", "email": "bob@example.com", "password": "password123"},
    )
    assert register.status_code == 201
    refresh_token = register.json()["refresh_token"]

    first = await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_token})
    assert first.status_code == 200

    second = await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_token})
    assert second.status_code == 401
    assert second.json()["detail"] == "Invalid or already used refresh token."
