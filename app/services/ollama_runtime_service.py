from __future__ import annotations

import asyncio
import logging
from typing import Any, Callable

from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool

from app.core.config import RuntimeConfigService


class OllamaRuntimeService:
    def __init__(self, *, config_service: RuntimeConfigService) -> None:
        self._config_service = config_service
        self._active = 0
        self._queued = 0
        self._lock = asyncio.Lock()
        self._semaphore = asyncio.Semaphore(1)
        self._semaphore_limit = 1
        self._logger = logging.getLogger(__name__)

    async def _ensure_semaphore(self) -> asyncio.Semaphore:
        settings = self._config_service.snapshot()
        limit = 1 if settings.ollama_lightweight_mode else max(1, int(settings.ollama_max_concurrency))
        async with self._lock:
            if limit != self._semaphore_limit:
                self._semaphore = asyncio.Semaphore(limit)
                self._semaphore_limit = limit
            return self._semaphore

    async def run(self, *, provider: str, operation: Callable[[], Any]) -> Any:
        if provider != "ollama":
            return await run_in_threadpool(operation)

        settings = self._config_service.snapshot()
        timeout = max(1, int(settings.ollama_task_timeout_seconds))
        if settings.ollama_lightweight_mode:
            timeout = min(timeout, 300)
        semaphore = await self._ensure_semaphore()

        async with self._lock:
            self._queued += 1
            queued = self._queued
        self._logger.info(
            "AI task queued",
            extra={"event": "ai_task_queued", "provider": provider, "queued": queued},
        )
        async with semaphore:
            async with self._lock:
                self._queued -= 1
                self._active += 1
                active = self._active
                queued = self._queued
            self._logger.info(
                "AI task started",
                extra={"event": "ai_task_started", "provider": provider, "active": active, "queued": queued},
            )
            try:
                return await asyncio.wait_for(run_in_threadpool(operation), timeout=timeout)
            except TimeoutError:
                self._logger.warning(
                    "Ollama task timed out",
                    extra={"event": "ai_task_timeout", "provider": provider, "timeout_seconds": timeout},
                )
                raise HTTPException(status_code=504, detail="Ollama request timed out. Please try again.")
            finally:
                async with self._lock:
                    self._active = max(0, self._active - 1)

    async def status(self) -> dict[str, Any]:
        settings = self._config_service.snapshot()
        async with self._lock:
            return {
                "active": self._active,
                "queued": self._queued,
                "max_concurrency": max(1, int(settings.ollama_max_concurrency)),
                "timeout_seconds": max(1, int(settings.ollama_task_timeout_seconds)),
                "lightweight_mode": bool(settings.ollama_lightweight_mode),
            }
