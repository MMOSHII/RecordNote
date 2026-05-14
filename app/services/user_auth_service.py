from __future__ import annotations

from typing import Any, Dict

from fastapi import HTTPException

import auth


class UserAuthService:
    def register(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        name = str(payload.get("name") or "").strip()
        email = str(payload.get("email") or "").strip()
        password = str(payload.get("password") or "")
        username_raw = payload.get("username")
        username = str(username_raw).strip() if username_raw is not None else None
        if not name or not email or not password:
            raise HTTPException(status_code=400, detail="name, email, and password are required.")
        user = auth.create_user(name, email, password, username=username)
        token = auth.create_access_token(user["id"])
        refresh_token = auth.create_refresh_token(user["id"])
        return {
            "token": token,
            "refresh_token": refresh_token,
            "expires_in": auth.JWT_EXPIRES_SECONDS,
            "user": {
                "name": user["name"],
                "email": user["email"],
                "username": user.get("username", ""),
                "picture": "",
            },
        }

    def login(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        identifier = str(
            payload.get("identifier") or payload.get("email") or payload.get("username") or ""
        ).strip()
        password = str(payload.get("password") or "")
        user = auth.authenticate_basic_user(identifier, password)
        token = auth.create_access_token(user["id"])
        refresh_token = auth.create_refresh_token(user["id"])
        return {
            "token": token,
            "refresh_token": refresh_token,
            "expires_in": auth.JWT_EXPIRES_SECONDS,
            "user": {
                "name": user["name"],
                "email": user["email"],
                "username": user.get("username", ""),
                "picture": "",
            },
        }

    def refresh(self, refresh_token: str) -> Dict[str, Any]:
        access, rotated_refresh = auth.rotate_refresh_token(refresh_token)
        return {"token": access, "refresh_token": rotated_refresh, "expires_in": auth.JWT_EXPIRES_SECONDS}

    def forgot_password(self, email: str) -> Dict[str, str]:
        user = auth.get_user_by_email(email)
        if user:
            reset_token = auth.create_reset_token(user["id"])
            auth.send_reset_email(email, reset_token)
        return {"message": "If that email is registered, a reset link has been sent."}

    def reset_password(self, token: str, new_password: str) -> Dict[str, str]:
        user_id = auth.consume_reset_token(token)
        auth.update_password(user_id, new_password)
        return {"message": "Password updated successfully."}

    def change_password(self, authorization: str, current_password: str, new_password: str) -> Dict[str, str]:
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail="Authentication required.")
        bearer_token = authorization[7:]
        user_id = auth.verify_basic_token(bearer_token)
        user = auth.get_user_by_id(user_id)
        if not user:
            raise HTTPException(status_code=404, detail="User not found.")
        user_full = auth.get_user_by_email(user["email"])
        if not user_full or not auth.verify_password(current_password, user_full["hashed_password"]):
            raise HTTPException(status_code=403, detail="Current password is incorrect.")
        auth.update_password(user_id, new_password)
        return {"message": "Password changed successfully."}

    def update_profile(self, authorization: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail="Authentication required.")
        bearer_token = authorization[7:].strip()
        user_id = auth.verify_basic_token(bearer_token)
        user = auth.get_user_by_id(user_id)
        if not user:
            raise HTTPException(status_code=404, detail="User not found.")
        email = payload.get("email")
        username = payload.get("username")
        if email is None and username is None:
            raise HTTPException(status_code=400, detail="At least one field (email or username) must be provided.")
        updated = auth.update_basic_profile(
            user_id,
            email=str(email) if email is not None else None,
            username=str(username) if username is not None else None,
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
