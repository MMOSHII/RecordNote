from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Optional
from uuid import uuid4

from fastapi import HTTPException

from app.services.chatbot_repository import ChatbotRepository
from app.services.rename_service import RenameService


class ConversationMemoryService:
    def __init__(self, *, repository: ChatbotRepository, rename_service: Optional[RenameService] = None) -> None:
        self._repository = repository
        self._rename_service = rename_service or RenameService()

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()

    def list_sessions(self, *, user_id: str, history_id: str) -> Dict[str, Any]:
        payload = self._repository.read_history_sessions(user_id=user_id, history_id=history_id)
        sessions = payload.get("sessions", [])
        summary = []
        for session in sorted(sessions, key=lambda item: str(item.get("updated_at", "")), reverse=True):
            messages = session.get("messages", [])
            preview = ""
            if messages:
                preview = str(messages[-1].get("content", ""))[:140]
            summary.append(
                {
                    "session_id": session.get("session_id"),
                    "title": session.get("title") or "Conversation",
                    "created_at": session.get("created_at"),
                    "updated_at": session.get("updated_at"),
                    "message_count": len(messages),
                    "preview": preview,
                    "metadata": session.get("metadata", {}),
                }
            )
        return {"history_id": history_id, "sessions": summary}

    def create_session(self, *, user_id: str, history_id: str, title: Optional[str] = None) -> Dict[str, Any]:
        payload = self._repository.read_history_sessions(user_id=user_id, history_id=history_id)
        now = self._now()
        session = {
            "session_id": uuid4().hex,
            "title": (title or "Conversation").strip()[:120] or "Conversation",
            "created_at": now,
            "updated_at": now,
            "metadata": {},
            "messages": [],
        }
        payload.setdefault("sessions", []).append(session)
        self._repository.write_history_sessions(user_id=user_id, history_id=history_id, payload=payload)
        return session

    def get_or_create_latest_session(self, *, user_id: str, history_id: str) -> Dict[str, Any]:
        payload = self._repository.read_history_sessions(user_id=user_id, history_id=history_id)
        sessions = payload.get("sessions", [])
        if not sessions:
            return self.create_session(user_id=user_id, history_id=history_id)
        latest = max(sessions, key=lambda item: str(item.get("updated_at", "")))
        return latest

    def get_session(
        self,
        *,
        user_id: str,
        session_id: str,
        offset: int = 0,
        limit: int = 100,
    ) -> Dict[str, Any]:
        found = self._repository.find_session(user_id=user_id, session_id=session_id)
        if not found:
            raise HTTPException(status_code=404, detail="Chat session not found.")
        session = found["payload"]["sessions"][found["session_index"]]
        messages = session.get("messages", [])
        page = messages[max(offset, 0): max(offset, 0) + max(limit, 1)]
        return {
            "history_id": found["history_id"],
            "session_id": session.get("session_id"),
            "title": session.get("title"),
            "created_at": session.get("created_at"),
            "updated_at": session.get("updated_at"),
            "metadata": session.get("metadata", {}),
            "messages": page,
            "pagination": {
                "offset": max(offset, 0),
                "limit": max(limit, 1),
                "total": len(messages),
                "has_more": max(offset, 0) + max(limit, 1) < len(messages),
            },
        }

    def append_message(
        self,
        *,
        user_id: str,
        session_id: str,
        role: str,
        content: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        found = self._repository.find_session(user_id=user_id, session_id=session_id)
        if not found:
            raise HTTPException(status_code=404, detail="Chat session not found.")
        payload = found["payload"]
        session = payload["sessions"][found["session_index"]]
        now = self._now()
        message = {
            "message_id": uuid4().hex,
            "role": role,
            "content": content,
            "created_at": now,
            "metadata": metadata or {},
        }
        session.setdefault("messages", []).append(message)
        if role == "user" and (session.get("title") in {"", "Conversation"}):
            session["title"] = content[:80] or "Conversation"
        session["updated_at"] = now
        self._repository.write_history_sessions(user_id=user_id, history_id=found["history_id"], payload=payload)
        return message

    def delete_session(self, *, user_id: str, session_id: str) -> Dict[str, Any]:
        found = self._repository.find_session(user_id=user_id, session_id=session_id)
        if not found:
            raise HTTPException(status_code=404, detail="Chat session not found.")
        payload = found["payload"]
        session = payload["sessions"].pop(found["session_index"])
        self._repository.write_history_sessions(user_id=user_id, history_id=found["history_id"], payload=payload)
        return {"session_id": session.get("session_id"), "deleted": True}

    def rename_session(self, *, user_id: str, session_id: str, title: str) -> Dict[str, Any]:
        found = self._repository.find_session(user_id=user_id, session_id=session_id)
        if not found:
            raise HTTPException(status_code=404, detail="Chat session not found.")
        payload = found["payload"]
        session = payload["sessions"][found["session_index"]]
        clean_title = self._rename_service.sanitize_title(title)
        session["title"] = clean_title
        session["updated_at"] = self._now()
        self._repository.write_history_sessions(user_id=user_id, history_id=found["history_id"], payload=payload)
        return {
            "history_id": found["history_id"],
            "session_id": session.get("session_id"),
            "title": clean_title,
            "updated_at": session["updated_at"],
        }
