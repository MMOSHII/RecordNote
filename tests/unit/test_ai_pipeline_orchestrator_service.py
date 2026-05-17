from __future__ import annotations

import asyncio
import time
from pathlib import Path

import pytest
from fastapi import HTTPException

from app.core.config import AppSettings, RuntimeConfigService
from app.services.ai_pipeline_orchestrator_service import AIPipelineOrchestratorService
from app.services.ollama_runtime_service import OllamaRuntimeService


class _SummaryStub:
    def __init__(self, sleep_seconds: float = 0.01, fail_first: bool = False):
        self.sleep_seconds = sleep_seconds
        self.fail_first = fail_first
        self.calls = 0

    def summarize(self, **kwargs):
        self.calls += 1
        time.sleep(self.sleep_seconds)
        if self.fail_first and self.calls == 1:
            raise RuntimeError("temporary summary failure")
        return {"summary": f"ok-{kwargs['file_name']}"}


class _FlashcardsStub:
    def __init__(self, sleep_seconds: float = 0.01):
        self.sleep_seconds = sleep_seconds

    def generate(self, **kwargs):
        time.sleep(self.sleep_seconds)
        return {"flashcards": kwargs["count"]}


class _VisualizationStub:
    def __init__(self, sleep_seconds: float = 0.01):
        self.sleep_seconds = sleep_seconds

    def visualize(self, **kwargs):
        time.sleep(self.sleep_seconds)
        return {"timeline_image": f"{kwargs['file_name']}.png"}


def _make_config(tmp_path: Path, **overrides) -> RuntimeConfigService:
    base = {
        "base_dir": str(tmp_path / "Data"),
        "config_store_path": str(tmp_path / "runtime_config.json"),
        "pipeline_worker_count": 1,
        "pipeline_queue_maxsize": 2,
        "pipeline_stage_max_concurrency": 2,
        "pipeline_task_timeout_seconds": 2,
        "pipeline_retry_attempts": 2,
        "pipeline_retry_backoff_seconds": 0.0,
        "ollama_max_concurrency": 1,
        "ollama_task_timeout_seconds": 5,
    }
    base.update(overrides)
    return RuntimeConfigService(AppSettings(**base))


@pytest.mark.asyncio
async def test_pipeline_orchestrator_parallel_success(tmp_path: Path):
    cfg = _make_config(tmp_path)
    service = AIPipelineOrchestratorService(
        config_service=cfg,
        summary_service=_SummaryStub(),
        flashcard_service=_FlashcardsStub(),
        visualization_service=_VisualizationStub(),
        ollama_runtime_service=OllamaRuntimeService(config_service=cfg),
    )

    result = await service.enqueue_and_wait(
        user_id="u1",
        folder_name="f1",
        file_name="meeting",
        provider="openai",
        model=None,
        api_key=None,
        flashcard_count=8,
        run_summary=True,
        run_flashcards=True,
        run_visualization=True,
        fail_fast=False,
        timeout_seconds=2,
    )

    assert result["status"] == "done"
    assert not result["errors"]
    assert set(result["results"]) == {"summary", "flashcards", "visualization"}
    await service.shutdown()


@pytest.mark.asyncio
async def test_pipeline_orchestrator_retries_and_recovers(tmp_path: Path):
    cfg = _make_config(tmp_path, pipeline_retry_attempts=2)
    summary = _SummaryStub(fail_first=True)
    service = AIPipelineOrchestratorService(
        config_service=cfg,
        summary_service=summary,
        flashcard_service=_FlashcardsStub(),
        visualization_service=_VisualizationStub(),
        ollama_runtime_service=OllamaRuntimeService(config_service=cfg),
    )

    result = await service.enqueue_and_wait(
        user_id="u1",
        folder_name="f1",
        file_name="meeting",
        provider="openai",
        model=None,
        api_key=None,
        flashcard_count=4,
        run_summary=True,
        run_flashcards=False,
        run_visualization=False,
        fail_fast=False,
        timeout_seconds=2,
    )

    assert result["status"] == "done"
    assert summary.calls == 2
    await service.shutdown()


@pytest.mark.asyncio
async def test_pipeline_orchestrator_timeout_marked_as_error(tmp_path: Path):
    cfg = _make_config(tmp_path, pipeline_retry_attempts=1)
    service = AIPipelineOrchestratorService(
        config_service=cfg,
        summary_service=_SummaryStub(sleep_seconds=1.5),
        flashcard_service=_FlashcardsStub(),
        visualization_service=_VisualizationStub(),
        ollama_runtime_service=OllamaRuntimeService(config_service=cfg),
    )

    result = await service.enqueue_and_wait(
        user_id="u1",
        folder_name="f1",
        file_name="meeting",
        provider="openai",
        model=None,
        api_key=None,
        flashcard_count=4,
        run_summary=True,
        run_flashcards=False,
        run_visualization=False,
        fail_fast=False,
        timeout_seconds=1,
    )

    assert result["status"] == "partial_failed"
    assert result["errors"]["summary"] == "timed out"
    await service.shutdown()


@pytest.mark.asyncio
async def test_pipeline_orchestrator_queue_full_returns_429(tmp_path: Path):
    cfg = _make_config(tmp_path, pipeline_queue_maxsize=1)
    service = AIPipelineOrchestratorService(
        config_service=cfg,
        summary_service=_SummaryStub(sleep_seconds=0.3),
        flashcard_service=_FlashcardsStub(sleep_seconds=0.3),
        visualization_service=_VisualizationStub(sleep_seconds=0.3),
        ollama_runtime_service=OllamaRuntimeService(config_service=cfg),
    )

    first = asyncio.create_task(
        service.enqueue_and_wait(
            user_id="u1",
            folder_name="f1",
            file_name="a",
            provider="openai",
            model=None,
            api_key=None,
            flashcard_count=2,
            run_summary=True,
            run_flashcards=False,
            run_visualization=False,
            fail_fast=False,
            timeout_seconds=2,
        )
    )
    await asyncio.sleep(0.05)

    second = asyncio.create_task(
        service.enqueue_and_wait(
            user_id="u1",
            folder_name="f1",
            file_name="b",
            provider="openai",
            model=None,
            api_key=None,
            flashcard_count=2,
            run_summary=True,
            run_flashcards=False,
            run_visualization=False,
            fail_fast=False,
            timeout_seconds=2,
        )
    )
    await asyncio.sleep(0.01)

    with pytest.raises(HTTPException) as exc:
        await service.enqueue_and_wait(
            user_id="u1",
            folder_name="f1",
            file_name="c",
            provider="openai",
            model=None,
            api_key=None,
            flashcard_count=2,
            run_summary=True,
            run_flashcards=False,
            run_visualization=False,
            fail_fast=False,
            timeout_seconds=2,
        )

    assert exc.value.status_code == 429
    await first
    await second
    await service.shutdown()
