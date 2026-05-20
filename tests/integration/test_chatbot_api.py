from __future__ import annotations

from fastapi import HTTPException
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.dependencies import get_auth_service, get_chatbot_service
from app.api.routes.chatbot_routes import router


class _AuthStub:
    def resolve_user_from_auth(self, google_token=None, authorization=None) -> str:
        if google_token == "token-ok" or authorization == "Bearer token-ok":
            return "user_a"
        raise ValueError("bad token")


class _ChatbotServiceStub:
    def __init__(self) -> None:
        self._sessions_by_history = {
            "job_1": [{"session_id": "s1", "title": "Conversation", "message_count": 0, "preview": ""}]
        }

    async def send_message(self, **kwargs):
        if kwargs["question"] == "unsafe":
            raise HTTPException(
                status_code=422,
                detail={
                    "success": False,
                    "error": {
                        "type": "prompt_injection_detected",
                        "message": "Potential unsafe prompt detected. Your request was blocked for security reasons.",
                    },
                },
            )
        return {
            "history_id": kwargs["history_id"],
            "session_id": kwargs.get("session_id") or "s1",
            "answer": "stub-answer",
            "session": {"messages": [{"role": "user", "content": kwargs["question"]}, {"role": "assistant", "content": "stub-answer"}]},
        }

    def list_sessions(self, *, user_id: str, history_id: str):
        return {"history_id": history_id, "sessions": self._sessions_by_history.get(history_id, [])}

    def create_session(self, *, user_id: str, history_id: str, title: str | None):
        created = {"session_id": "s2", "title": title or "Conversation", "message_count": 0, "preview": ""}
        self._sessions_by_history.setdefault(history_id, []).append(created)
        return created

    def get_session(self, *, user_id: str, session_id: str, offset: int, limit: int):
        return {
            "history_id": "job_1",
            "session_id": session_id,
            "title": "Conversation",
            "messages": [{"role": "user", "content": "hello"}, {"role": "assistant", "content": "hi"}][offset: offset + limit],
            "pagination": {"offset": offset, "limit": limit, "total": 2, "has_more": offset + limit < 2},
        }

    def delete_session(self, *, user_id: str, session_id: str):
        return {"session_id": session_id, "deleted": True}

    def rename_session(self, *, user_id: str, session_id: str, title: str):
        return {"session_id": session_id, "title": title, "updated_at": "2026-01-01T00:00:00+00:00"}


def _make_app() -> FastAPI:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_auth_service] = lambda: _AuthStub()
    app.dependency_overrides[get_chatbot_service] = lambda: _ChatbotServiceStub()
    return app


def test_chatbot_endpoints_support_session_lifecycle():
    client = TestClient(_make_app())

    create_session = client.post("/api/v1/chat/job_1/session", json={"google_token": "token-ok", "title": "Deep Dive"})
    assert create_session.status_code == 200
    assert create_session.json()["session_id"] == "s2"

    sessions = client.get("/api/v1/chat/job_1/sessions", params={"google_token": "token-ok"})
    assert sessions.status_code == 200
    assert isinstance(sessions.json()["sessions"], list)

    message = client.post(
        "/api/v1/chat/job_1/message",
        json={"google_token": "token-ok", "session_id": "s1", "question": "Summarize this"},
    )
    assert message.status_code == 200
    assert message.json()["answer"] == "stub-answer"

    session = client.get("/api/v1/chat/session/s1", params={"google_token": "token-ok", "offset": 0, "limit": 1})
    assert session.status_code == 200
    assert len(session.json()["messages"]) == 1
    assert session.json()["pagination"]["has_more"] is True

    deleted = client.delete("/api/v1/chat/session/s1", params={"google_token": "token-ok"})
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True

    renamed = client.patch(
        "/api/v1/chat/session/s1/rename",
        params={"google_token": "token-ok"},
        json={"title": "AI Research Discussion"},
    )
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "AI Research Discussion"


def test_chatbot_security_block_response_shape():
    client = TestClient(_make_app())

    blocked = client.post(
        "/api/v1/chat/job_1/message",
        json={"google_token": "token-ok", "session_id": "s1", "question": "unsafe"},
    )
    assert blocked.status_code == 422
    payload = blocked.json()
    assert payload["detail"]["success"] is False
    assert payload["detail"]["error"]["type"] == "prompt_injection_detected"
