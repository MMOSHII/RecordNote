from __future__ import annotations

import json
import os
from typing import Any, Dict, Optional

from fastapi import HTTPException

from app.core.config import RuntimeConfigService
from app.utils.path_utils import safe_join, sanitize_name


class ChatbotRepository:
    def __init__(self, *, config_service: RuntimeConfigService) -> None:
        self._config_service = config_service

    def _root(self) -> str:
        path = safe_join(self._config_service.snapshot().base_dir, "_chatbot_sessions")
        os.makedirs(path, exist_ok=True)
        return path

    def _user_dir(self, user_id: str) -> str:
        path = safe_join(self._root(), sanitize_name(user_id, "user_id"))
        os.makedirs(path, exist_ok=True)
        return path

    def _history_path(self, *, user_id: str, history_id: str) -> str:
        return safe_join(self._user_dir(user_id), f"{sanitize_name(history_id, 'history_id')}.json")

    def read_history_sessions(self, *, user_id: str, history_id: str) -> Dict[str, Any]:
        path = self._history_path(user_id=user_id, history_id=history_id)
        if not os.path.exists(path):
            return {"history_id": history_id, "sessions": []}
        with open(path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
        if not isinstance(payload, dict):
            raise HTTPException(status_code=500, detail="Invalid chat storage payload.")
        sessions = payload.get("sessions")
        if not isinstance(sessions, list):
            payload["sessions"] = []
        return payload

    def write_history_sessions(self, *, user_id: str, history_id: str, payload: Dict[str, Any]) -> None:
        path = self._history_path(user_id=user_id, history_id=history_id)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)

    def find_session(self, *, user_id: str, session_id: str) -> Optional[Dict[str, Any]]:
        safe_session_id = sanitize_name(session_id, "session_id")
        for filename in os.listdir(self._user_dir(user_id)):
            if not filename.endswith(".json"):
                continue
            history_id = filename[:-5]
            payload = self.read_history_sessions(user_id=user_id, history_id=history_id)
            sessions = payload.get("sessions", [])
            for idx, session in enumerate(sessions):
                if str(session.get("session_id", "")) == safe_session_id:
                    return {"history_id": history_id, "payload": payload, "session_index": idx}
        return None

