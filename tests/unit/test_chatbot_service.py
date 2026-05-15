from __future__ import annotations

from pathlib import Path

import pytest

from app.core.config import AppSettings, RuntimeConfigService
from app.services.chatbot_repository import ChatbotRepository
from app.services.chatbot_service import ChatbotService
from app.services.conversation_memory_service import ConversationMemoryService


class _ContextBuilderStub:
    def __init__(self, job_dir: Path):
        self._job_dir = job_dir

    def build(self, *, user_id: str, history_id: str, context_window_chars=None):
        return {
            "context": f"context for {user_id}:{history_id}",
            "manifest": {"file_name": "meeting"},
            "job_dir": str(self._job_dir),
        }


class _AIManagerStub:
    async def answer(self, *, provider, model, api_key, context, question, history, language):
        return {"answer": f"answer:{question}:{len(history)}:{language}"}


@pytest.mark.asyncio
async def test_chatbot_service_persists_conversation_flow(tmp_path: Path):
    base_dir = tmp_path / "Data"
    job_dir = base_dir / "user_a" / "job_1"
    job_dir.mkdir(parents=True, exist_ok=True)

    cfg = RuntimeConfigService(
        AppSettings(
            base_dir=str(base_dir),
            config_store_path=str(tmp_path / "runtime.json"),
        )
    )
    memory_service = ConversationMemoryService(repository=ChatbotRepository(config_service=cfg))
    service = ChatbotService(
        context_builder_service=_ContextBuilderStub(job_dir),
        ai_inference_manager=_AIManagerStub(),
        conversation_memory_service=memory_service,
    )

    first = await service.send_message(
        user_id="user_a",
        history_id="job_1",
        question="What happened?",
        session_id=None,
        provider="ollama",
        model=None,
        api_key=None,
        context_window_chars=5000,
    )
    session_id = first["session_id"]
    assert first["answer"].startswith("answer:What happened?:0:")
    assert len(first["session"]["messages"]) == 2

    second = await service.send_message(
        user_id="user_a",
        history_id="job_1",
        question="Follow up",
        session_id=session_id,
        provider="ollama",
        model=None,
        api_key=None,
        context_window_chars=5000,
    )
    assert second["session_id"] == session_id
    assert len(second["session"]["messages"]) == 4
    assert second["session"]["messages"][-1]["role"] == "assistant"

