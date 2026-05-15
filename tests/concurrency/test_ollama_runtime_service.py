from __future__ import annotations

import asyncio
import time
from pathlib import Path

import pytest

from app.core.config import AppSettings, RuntimeConfigService
from app.services.ollama_runtime_service import OllamaRuntimeService


@pytest.mark.asyncio
async def test_ollama_runtime_enforces_single_concurrency(tmp_path: Path):
    service = OllamaRuntimeService(
        config_service=RuntimeConfigService(
            AppSettings(
                config_store_path=str(Path(tmp_path) / "runtime_config.json"),
                ollama_max_concurrency=1,
                ollama_task_timeout_seconds=30,
            )
        )
    )

    active = 0
    max_active = 0

    def task():
        nonlocal active, max_active
        active += 1
        max_active = max(max_active, active)
        time.sleep(0.08)
        active -= 1
        return "ok"

    results = await asyncio.gather(
        service.run(provider="ollama", operation=task),
        service.run(provider="ollama", operation=task),
        service.run(provider="ollama", operation=task),
    )
    assert results == ["ok", "ok", "ok"]
    assert max_active == 1

