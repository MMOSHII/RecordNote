from __future__ import annotations

import logging
import time
from collections import OrderedDict
from typing import Any, Dict, Optional

from app.services.ollama_runtime_service import OllamaRuntimeService


class AIInferenceManager:
    def __init__(self, *, ollama_runtime_service: OllamaRuntimeService) -> None:
        self._ollama_runtime_service = ollama_runtime_service
        self._provider_cache: "OrderedDict[tuple[str, Optional[str], Optional[str]], Any]" = OrderedDict()
        self._provider_cache_size = 6
        self._logger = logging.getLogger(__name__)

    @staticmethod
    def _make_provider(name: str, model: Optional[str], api_key: Optional[str]):
        from app.utils import make_provider

        return make_provider(name, model=model, api_key=api_key)

    @staticmethod
    def _chat_with_transcript(llm, context: str, question: str, history, language: str) -> str:
        from app.utils import chat_with_transcript

        return chat_with_transcript(llm, context, question, history=history, language=language)

    def _get_provider(self, provider: str, model: Optional[str], api_key: Optional[str]):
        key = (provider, model, api_key)
        cached = self._provider_cache.get(key)
        if cached is not None:
            self._provider_cache.move_to_end(key)
            return cached
        llm = self._make_provider(provider, model=model, api_key=api_key)
        self._provider_cache[key] = llm
        self._provider_cache.move_to_end(key)
        while len(self._provider_cache) > self._provider_cache_size:
            self._provider_cache.popitem(last=False)
        return llm

    async def answer(
        self,
        *,
        provider: str,
        model: Optional[str],
        api_key: Optional[str],
        context: str,
        question: str,
        history: list[dict[str, str]],
        language: str,
    ) -> Dict[str, Any]:
        llm = self._get_provider(provider, model, api_key)
        started = time.monotonic()
        try:
            answer = await self._ollama_runtime_service.run(
                provider=provider,
                operation=lambda: self._chat_with_transcript(llm, context, question, history=history, language=language),
            )
            return {"answer": answer}
        finally:
            elapsed_ms = int((time.monotonic() - started) * 1000)
            self._logger.info(
                "AI inference completed",
                extra={"event": "ai_inference_completed", "provider": provider, "elapsed_ms": elapsed_ms},
            )
