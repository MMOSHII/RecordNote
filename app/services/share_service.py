from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional
from uuid import uuid4

from fastapi import HTTPException

from app.core.config import RuntimeConfigService
from app.services.rename_service import RenameService
from app.services.share_repository import ShareRepository


class ShareService:
    def __init__(
        self,
        *,
        config_service: RuntimeConfigService,
        share_repository: ShareRepository,
        rename_service: Optional[RenameService] = None,
    ) -> None:
        self._config_service = config_service
        self._share_repository = share_repository
        self._rename_service = rename_service or RenameService()

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)

    @staticmethod
    def _iso(value: Optional[datetime]) -> Optional[str]:
        return value.isoformat() if value else None

    def _secret(self) -> str:
        settings = self._config_service.snapshot()
        secret = settings.share_url_secret or os.getenv("JWT_SECRET", "") or settings.config_admin_token
        if not secret:
            raise HTTPException(status_code=500, detail="Share URL secret is not configured.")
        return secret

    @staticmethod
    def _token_hash(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    def _sign(self, share_id: str, token: str) -> str:
        payload = f"{share_id}.{token}".encode("utf-8")
        return hmac.new(self._secret().encode("utf-8"), payload, hashlib.sha256).hexdigest()

    def create_share(
        self,
        *,
        user_id: str,
        folder_name: str,
        expires_in_hours: Optional[int],
        base_public_url: str,
    ) -> Dict[str, Any]:
        snapshot = self._share_repository.read_job_snapshot(user_id=user_id, folder_name=folder_name)
        share_id = uuid4().hex
        share_token = secrets.token_urlsafe(32)
        signature = self._sign(share_id, share_token)
        now = self._now()
        settings = self._config_service.snapshot()
        expiry_hours = expires_in_hours or settings.share_default_expiry_hours
        expires_at = now + timedelta(hours=expiry_hours) if expiry_hours else None
        record = {
            "share_id": share_id,
            "owner_user_id": user_id,
            "folder_name": folder_name,
            "created_at": self._iso(now),
            "expires_at": self._iso(expires_at),
            "revoked": False,
            "token_hash": self._token_hash(share_token),
            "payload": snapshot,
        }
        self._share_repository.save_share(record)
        public_url = f"{base_public_url.rstrip('/')}/{share_id}?token={share_token}&sig={signature}"
        return {"share_id": share_id, "public_url": public_url, "expires_at": self._iso(expires_at)}

    def revoke_share(self, *, user_id: str, share_id: str) -> Dict[str, Any]:
        record = self._share_repository.read_share(share_id)
        if record.get("owner_user_id") != user_id:
            raise HTTPException(status_code=404, detail="Share not found.")
        record["revoked"] = True
        record["revoked_at"] = self._iso(self._now())
        self._share_repository.save_share(record)
        return {"share_id": share_id, "revoked": True}

    def get_public_share(self, *, share_id: str, token: str, sig: str) -> Dict[str, Any]:
        record = self._share_repository.read_share(share_id)
        if record.get("revoked"):
            raise HTTPException(status_code=404, detail="Shared resource not found.")
        expires_at_raw = record.get("expires_at")
        if isinstance(expires_at_raw, str) and expires_at_raw:
            expires_at = datetime.fromisoformat(expires_at_raw)
            if expires_at <= self._now():
                raise HTTPException(status_code=404, detail="Shared resource not found.")

        expected_sig = self._sign(share_id, token)
        if not hmac.compare_digest(sig, expected_sig):
            raise HTTPException(status_code=404, detail="Shared resource not found.")
        if not hmac.compare_digest(record.get("token_hash", ""), self._token_hash(token)):
            raise HTTPException(status_code=404, detail="Shared resource not found.")

        payload = record.get("payload") or {}
        return {
            "share_id": share_id,
            "metadata": payload.get("metadata", {}),
            "transcript": payload.get("transcript", ""),
            "summary": payload.get("summary", ""),
            "visualization": payload.get("visualization"),
            "flashcards": payload.get("flashcards", []),
            "expires_at": record.get("expires_at"),
        }

    def rename_share(self, *, user_id: str, share_id: str, title: str) -> Dict[str, Any]:
        record = self._share_repository.read_share(share_id)
        if record.get("owner_user_id") != user_id:
            raise HTTPException(status_code=404, detail="Share not found.")
        clean_title = self._rename_service.sanitize_title(title)
        record["updated_at"] = self._iso(self._now())
        record["title"] = clean_title
        payload = record.setdefault("payload", {})
        metadata = payload.setdefault("metadata", {})
        metadata["title"] = clean_title
        self._share_repository.save_share(record)
        return {"share_id": share_id, "title": clean_title, "updated_at": record["updated_at"]}
