from __future__ import annotations

import hmac
import os
import shutil
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from fastapi import HTTPException

from app.core.config import RuntimeConfigService
from app.repositories.user_repository import UserRepository
from app.services.email_service import EmailService
from app.services.password_service import PasswordService
from app.services.session_service import SessionService
from app.services.token_service import TokenService
from app.services.username_service import UsernameService


class AuthService:
    def __init__(self, config_service: RuntimeConfigService):
        self._config_service = config_service
        self._api_token_map: Dict[str, str] = {}

    @staticmethod
    def parse_api_tokens(env_val: Optional[str]) -> Dict[str, str]:
        if not env_val:
            return {}
        result: Dict[str, str] = {}
        for entry in env_val.split(","):
            entry = entry.strip()
            if not entry:
                continue
            if ":" in entry:
                token_part, _, uid_part = entry.partition(":")
                token_part = token_part.strip()
                uid_part = uid_part.strip()
            else:
                token_part = entry
                uid_part = ""
            if token_part:
                result[token_part] = uid_part or "api_user"
        return result

    def refresh_runtime(self) -> None:
        settings = self._config_service.snapshot()
        self._api_token_map = self.parse_api_tokens(settings.api_tokens)

    def configured_api_token_count(self) -> int:
        return len(self._api_token_map)

    def check_api_token(self, token: str) -> Optional[str]:
        for configured_token, user_id in self._api_token_map.items():
            if hmac.compare_digest(token, configured_token):
                return user_id
        return None

    def resolve_user(self, token: str) -> str:
        api_user_id = self.check_api_token(token)
        if api_user_id is not None:
            safe_id = os.path.basename(api_user_id.strip())
            if not safe_id:
                raise HTTPException(status_code=500, detail="Invalid API token user_id configuration.")
            return safe_id
        from app import auth

        try:
            raw_id = auth.resolve_user_id(token, google_client_id=self._config_service.snapshot().google_client_id)
        except Exception:
            raise HTTPException(status_code=401, detail="Invalid or expired token.")
        safe_id = os.path.basename(raw_id.strip())
        if not safe_id:
            raise HTTPException(status_code=401, detail="Invalid user identity.")
        return safe_id

    @staticmethod
    def extract_bearer_token(authorization: Optional[str]) -> str:
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail="Authentication required.")
        token = authorization[7:].strip()
        if not token:
            raise HTTPException(status_code=401, detail="Authentication required.")
        return token

    def resolve_user_from_auth(self, google_token: Optional[str] = None, authorization: Optional[str] = None) -> str:
        token = self.extract_bearer_token(authorization) if authorization is not None else (google_token or "").strip()
        if not token:
            raise HTTPException(status_code=401, detail="Authentication required.")
        return self.resolve_user(token)


class ModularAuthService:
    def __init__(
        self,
        *,
        users: UserRepository,
        passwords: PasswordService,
        usernames: UsernameService,
        tokens: TokenService,
        email_service: EmailService,
        sessions: SessionService,
        username_change_cooldown_days: int,
        max_failed_logins: int,
        lockout_minutes: int,
        base_dir: str,
    ):
        self._users = users
        self._passwords = passwords
        self._usernames = usernames
        self._tokens = tokens
        self._email = email_service
        self._sessions = sessions
        self._username_change_cooldown_days = username_change_cooldown_days
        self._max_failed_logins = max_failed_logins
        self._lockout_minutes = lockout_minutes
        self._base_dir = base_dir

    async def register(self, payload: Dict[str, Any], *, ip_address: str = "", user_agent: str = "") -> Dict[str, Any]:
        name = str(payload.get("name") or "").strip()
        email = str(payload.get("email") or "").strip()
        password = str(payload.get("password") or "")
        username_raw = payload.get("username")
        username = str(username_raw).strip() if username_raw is not None else None
        if not name or not email or not password:
            raise HTTPException(status_code=400, detail="name, email, and password are required.")

        try:
            self._passwords.validate_strength(password)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

        if username:
            try:
                clean_username, normalized_username = await self._usernames.ensure_unique(username)
            except ValueError as exc:
                message = str(exc)
                status = 409 if "taken" in message else 400
                raise HTTPException(status_code=status, detail=message)
        else:
            clean_username = await self._usernames.generate_unique(email.split("@")[0] or name)
            normalized_username = clean_username.lower()

        user = await self._users.create(
            name=name,
            email=email,
            hashed_password=self._passwords.hash(password),
            username=clean_username,
            normalized_username=normalized_username,
        )
        session = await self._sessions.create_session(user["id"], ip_address=ip_address, user_agent=user_agent)
        token = self._tokens.issue_access_token(user["id"])
        refresh_token = await self._tokens.issue_refresh_token(user["id"], session_id=session["id"])
        return {
            "token": token,
            "refresh_token": refresh_token,
            "expires_in": self._tokens.access_expires_seconds,
            "user": {
                "name": user["name"],
                "email": user["email"],
                "username": user.get("username", ""),
                "picture": "",
            },
        }

    async def login(self, payload: Dict[str, Any], *, ip_address: str = "", user_agent: str = "") -> Dict[str, Any]:
        identifier = str(payload.get("identifier") or payload.get("email") or payload.get("username") or "").strip()
        password = str(payload.get("password") or "")
        if not identifier:
            raise HTTPException(status_code=401, detail="Incorrect email/username or password.")

        user = await (self._users.get_by_email(identifier) if "@" in identifier else self._users.get_by_username(identifier))
        if not user:
            raise HTTPException(status_code=401, detail="Incorrect email/username or password.")

        locked_until = user.get("locked_until")
        now_ts = datetime.now(timezone.utc).timestamp()
        if locked_until and now_ts < float(locked_until):
            raise HTTPException(status_code=429, detail="Too many failed login attempts. Please try again later.")

        if not self._passwords.verify(password, str(user.get("hashed_password") or "")):
            failed_count = int(user.get("failed_login_count") or 0) + 1
            next_locked_until = None
            if failed_count >= self._max_failed_logins:
                next_locked_until = (datetime.now(timezone.utc) + timedelta(minutes=self._lockout_minutes)).timestamp()
                failed_count = 0
            await self._users.update_failed_login_state(user["id"], failed_count, next_locked_until)
            raise HTTPException(status_code=401, detail="Incorrect email/username or password.")

        await self._users.update_failed_login_state(user["id"], 0, None)
        session = await self._sessions.create_session(user["id"], ip_address=ip_address, user_agent=user_agent)
        token = self._tokens.issue_access_token(user["id"])
        refresh_token = await self._tokens.issue_refresh_token(user["id"], session_id=session["id"])
        return {
            "token": token,
            "refresh_token": refresh_token,
            "expires_in": self._tokens.access_expires_seconds,
            "user": {
                "name": user["name"],
                "email": user["email"],
                "username": user.get("username", ""),
                "picture": "",
            },
        }

    async def refresh(self, refresh_token: str) -> Dict[str, Any]:
        access, rotated_refresh, session_id = await self._tokens.rotate_refresh_token(refresh_token)
        await self._sessions.touch_session(session_id)
        return {"token": access, "refresh_token": rotated_refresh, "expires_in": self._tokens.access_expires_seconds}

    async def forgot_password(self, email: str) -> Dict[str, str]:
        user = await self._users.get_by_email(email)
        if user:
            reset_token = await self._tokens.issue_reset_token(user["id"])
            await self._email.send_password_reset(email, reset_token)
        return {"message": "If that email is registered, a reset link has been sent."}

    async def reset_password(self, token: str, new_password: str) -> Dict[str, str]:
        try:
            self._passwords.validate_strength(new_password)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        user_id = await self._tokens.consume_reset_token(token)
        await self._users.update_password(user_id, self._passwords.hash(new_password))
        await self._sessions.revoke_all_user_sessions(user_id)
        return {"message": "Password updated successfully."}

    async def change_password(self, authorization: str, current_password: str, new_password: str) -> Dict[str, str]:
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail="Authentication required.")
        bearer_token = authorization[7:]
        user_id = self._tokens.verify_access_token(bearer_token)
        user = await self._users.get_by_id(user_id)
        if not user:
            raise HTTPException(status_code=404, detail="User not found.")
        user_full = await self._users.get_by_email(user["email"])
        if not user_full or not self._passwords.verify(current_password, user_full["hashed_password"]):
            raise HTTPException(status_code=403, detail="Current password is incorrect.")
        try:
            self._passwords.validate_strength(new_password)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        await self._users.update_password(user_id, self._passwords.hash(new_password))
        await self._sessions.revoke_all_user_sessions(user_id)
        return {"message": "Password changed successfully."}

    async def update_profile(self, authorization: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail="Authentication required.")
        bearer_token = authorization[7:].strip()
        user_id = self._tokens.verify_access_token(bearer_token)
        user = await self._users.get_by_id(user_id)
        if not user:
            raise HTTPException(status_code=404, detail="User not found.")

        email = payload.get("email")
        username = payload.get("username")
        if email is None and username is None:
            raise HTTPException(status_code=400, detail="At least one field (email or username) must be provided.")

        user_full = await self._users.get_by_email(user["email"])
        if not user_full:
            raise HTTPException(status_code=404, detail="User not found.")

        next_email = user_full["email"]
        if email is not None:
            candidate_email = str(email).strip().lower()
            if not candidate_email:
                raise HTTPException(status_code=400, detail="Email is required.")
            if candidate_email != user_full["email"]:
                existing = await self._users.get_by_email(candidate_email)
                if existing and existing["id"] != user_id:
                    raise HTTPException(status_code=409, detail="An account with this email already exists.")
                next_email = candidate_email

        next_username = user_full.get("username") or ""
        next_username_normalized = user_full.get("username_normalized") or next_username.lower()
        next_username_updated_at = user_full.get("username_updated_at")
        if username is not None:
            try:
                clean_username, normalized_username = await self._usernames.ensure_unique(
                    str(username),
                    exclude_user_id=user_id,
                )
            except ValueError as exc:
                message = str(exc)
                status = 409 if "taken" in message else 400
                raise HTTPException(status_code=status, detail=message)

            if normalized_username != (user_full.get("username_normalized") or ""):
                last_updated_raw = user_full.get("username_updated_at")
                if last_updated_raw:
                    try:
                        normalized = str(last_updated_raw).replace("Z", "+00:00")
                        previous = datetime.fromisoformat(normalized)
                        if previous.tzinfo is None:
                            previous = previous.replace(tzinfo=timezone.utc)
                        previous = previous.astimezone(timezone.utc)
                    except Exception:
                        previous = datetime.now(timezone.utc) - timedelta(days=self._username_change_cooldown_days + 1)
                    cooldown_end = previous + timedelta(days=self._username_change_cooldown_days)
                    if datetime.now(timezone.utc) < cooldown_end:
                        remaining_seconds = max(0, (cooldown_end - datetime.now(timezone.utc)).total_seconds())
                        remaining_days = max(1, int((remaining_seconds + (86400 - 1)) // 86400))
                        raise HTTPException(
                            status_code=429,
                            detail=f"Username can only be changed every {self._username_change_cooldown_days} days. Try again in {remaining_days} day(s).",
                        )
                next_username = clean_username
                next_username_normalized = normalized_username
                next_username_updated_at = datetime.now(timezone.utc).isoformat()

        updated = await self._users.update_profile(
            user_id,
            email=next_email,
            username=next_username,
            normalized_username=next_username_normalized,
            username_updated_at=next_username_updated_at or datetime.now(timezone.utc).isoformat(),
        )
        return {
            "message": "Profile updated successfully.",
            "user": {
                "name": updated["name"],
                "email": updated["email"],
                "username": updated.get("username", ""),
                "picture": "",
            },
            "username_updated_at": updated.get("username_updated_at"),
        }

    async def delete_account(self, authorization: str, password: str) -> Dict[str, str]:
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail="Authentication required.")
        bearer_token = authorization[7:].strip()
        user_id = self._tokens.verify_access_token(bearer_token)
        user = await self._users.get_by_id(user_id)
        if not user:
            raise HTTPException(status_code=404, detail="User not found.")

        user_full = await self._users.get_by_email(user["email"])
        if not user_full or not self._passwords.verify(password, user_full["hashed_password"]):
            raise HTTPException(status_code=403, detail="Password confirmation failed.")

        await self._sessions.revoke_all_user_sessions(user_id)
        await self._users.delete_by_id(user_id)

        user_dir = os.path.join(self._base_dir, os.path.basename(user_id.strip()))
        if os.path.exists(user_dir):
            shutil.rmtree(user_dir, ignore_errors=True)

        return {"message": "Account deleted successfully. Please sign in again if needed."}
