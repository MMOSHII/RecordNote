from __future__ import annotations

from pathlib import Path

from app.core.config import AppSettings, RuntimeConfigService
from app.services.chatbot_repository import ChatbotRepository
from app.services.conversation_memory_service import ConversationMemoryService


def _make_service(tmp_path: Path) -> ConversationMemoryService:
    cfg = RuntimeConfigService(
        AppSettings(
            base_dir=str(tmp_path / "Data"),
            config_store_path=str(tmp_path / "runtime.json"),
        )
    )
    repository = ChatbotRepository(config_service=cfg)
    return ConversationMemoryService(repository=repository)


def test_memory_service_persists_multi_session_messages(tmp_path: Path):
    service = _make_service(tmp_path)
    user_id = "user_a"
    history_id = "job_1"

    first = service.create_session(user_id=user_id, history_id=history_id, title="First")
    second = service.create_session(user_id=user_id, history_id=history_id, title="Second")
    assert first["session_id"] != second["session_id"]

    service.append_message(user_id=user_id, session_id=first["session_id"], role="user", content="hello")
    service.append_message(user_id=user_id, session_id=first["session_id"], role="assistant", content="hi")
    service.append_message(user_id=user_id, session_id=second["session_id"], role="user", content="another")

    listing = service.list_sessions(user_id=user_id, history_id=history_id)
    assert len(listing["sessions"]) == 2
    by_id = {item["session_id"]: item for item in listing["sessions"]}
    assert by_id[first["session_id"]]["message_count"] == 2
    assert by_id[second["session_id"]]["message_count"] == 1

    page = service.get_session(user_id=user_id, session_id=first["session_id"], offset=0, limit=1)
    assert len(page["messages"]) == 1
    assert page["pagination"]["has_more"] is True

    delete_result = service.delete_session(user_id=user_id, session_id=second["session_id"])
    assert delete_result["deleted"] is True
    updated = service.list_sessions(user_id=user_id, history_id=history_id)
    assert len(updated["sessions"]) == 1

