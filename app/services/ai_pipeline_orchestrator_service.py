from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool

from app.core.config import RuntimeConfigService
from app.services.flashcard_service import FlashcardService
from app.services.ollama_runtime_service import OllamaRuntimeService
from app.services.summary_service import SummaryService
from app.services.visualization_service import VisualizationService


@dataclass
class _PipelineJob:
    user_id: str
    folder_name: str
    file_name: str
    provider: str
    model: str | None
    api_key: str | None
    flashcard_count: int
    run_summary: bool
    run_flashcards: bool
    run_visualization: bool
    fail_fast: bool
    timeout_seconds: int | None
    created_at: float
    future: asyncio.Future[dict[str, Any]]


class AIPipelineOrchestratorService:
    def __init__(
        self,
        *,
        config_service: RuntimeConfigService,
        summary_service: SummaryService,
        flashcard_service: FlashcardService,
        visualization_service: VisualizationService,
        ollama_runtime_service: OllamaRuntimeService,
        logger: logging.Logger | None = None,
    ) -> None:
        self._config_service = config_service
        self._summary_service = summary_service
        self._flashcard_service = flashcard_service
        self._visualization_service = visualization_service
        self._ollama_runtime_service = ollama_runtime_service
        self._logger = logger or logging.getLogger(__name__)

        self._lock = asyncio.Lock()
        self._queue: asyncio.Queue[_PipelineJob] | None = None
        self._workers: list[asyncio.Task[Any]] = []
        self._active_jobs = 0

    async def _ensure_workers(self) -> None:
        settings = self._config_service.snapshot()
        queue_size = max(1, int(settings.pipeline_queue_maxsize))
        worker_count = max(1, int(settings.pipeline_worker_count))
        if settings.pipeline_lightweight_mode:
            worker_count = 1

        old_workers: list[asyncio.Task[Any]] = []
        async with self._lock:
            if self._queue is None:
                self._queue = asyncio.Queue(maxsize=queue_size)
            if len(self._workers) == worker_count and all(not w.done() for w in self._workers):
                return

            old_workers = list(self._workers)
            self._workers = [
                asyncio.create_task(self._worker_loop(index), name=f"pipeline-worker-{index}")
                for index in range(worker_count)
            ]
        for worker in old_workers:
            worker.cancel()
        if old_workers:
            await asyncio.gather(*old_workers, return_exceptions=True)

    async def enqueue_and_wait(
        self,
        *,
        user_id: str,
        folder_name: str,
        file_name: str,
        provider: str,
        model: str | None,
        api_key: str | None,
        flashcard_count: int,
        run_summary: bool,
        run_flashcards: bool,
        run_visualization: bool,
        fail_fast: bool,
        timeout_seconds: int | None,
    ) -> dict[str, Any]:
        if not (run_summary or run_flashcards or run_visualization):
            raise HTTPException(status_code=400, detail="At least one pipeline stage must be enabled.")

        await self._ensure_workers()
        assert self._queue is not None

        loop = asyncio.get_running_loop()
        future: asyncio.Future[dict[str, Any]] = loop.create_future()
        job = _PipelineJob(
            user_id=user_id,
            folder_name=folder_name,
            file_name=file_name,
            provider=provider,
            model=model,
            api_key=api_key,
            flashcard_count=flashcard_count,
            run_summary=run_summary,
            run_flashcards=run_flashcards,
            run_visualization=run_visualization,
            fail_fast=fail_fast,
            timeout_seconds=timeout_seconds,
            created_at=time.monotonic(),
            future=future,
        )

        try:
            self._queue.put_nowait(job)
        except asyncio.QueueFull:
            self._logger.warning(
                "Pipeline queue full",
                extra={"event": "pipeline_queue_full", "queue_size": self._queue.qsize()},
            )
            raise HTTPException(status_code=429, detail="Pipeline queue is full. Please retry shortly.")

        self._logger.info(
            "Pipeline job enqueued",
            extra={"event": "pipeline_job_enqueued", "queue_size": self._queue.qsize()},
        )
        return await future

    async def _worker_loop(self, worker_index: int) -> None:
        assert self._queue is not None
        while True:
            job = await self._queue.get()
            async with self._lock:
                self._active_jobs += 1
            try:
                result = await self._run_job(job)
                if not job.future.done():
                    job.future.set_result(result)
            except asyncio.CancelledError:
                if not job.future.done():
                    job.future.set_exception(HTTPException(status_code=503, detail="Pipeline worker cancelled."))
                raise
            except Exception as exc:  # noqa: BLE001
                if not job.future.done():
                    job.future.set_exception(exc)
            finally:
                async with self._lock:
                    self._active_jobs = max(0, self._active_jobs - 1)
                self._queue.task_done()
                self._logger.info(
                    "Pipeline job finished",
                    extra={
                        "event": "pipeline_job_finished",
                        "worker_index": worker_index,
                        "queue_size": self._queue.qsize(),
                    },
                )

    async def _run_job(self, job: _PipelineJob) -> dict[str, Any]:
        settings = self._config_service.snapshot()
        timeout = job.timeout_seconds or max(1, int(settings.pipeline_task_timeout_seconds))
        stage_concurrency = max(1, int(settings.pipeline_stage_max_concurrency))
        if settings.pipeline_lightweight_mode:
            stage_concurrency = 1
            timeout = min(timeout, 300)

        stage_semaphore = asyncio.Semaphore(stage_concurrency)
        retries = max(1, int(settings.pipeline_retry_attempts))
        retry_backoff = max(0.0, float(settings.pipeline_retry_backoff_seconds))

        async def run_stage(
            name: str,
            fn: Callable[[], Awaitable[dict[str, Any]]],
        ) -> tuple[str, dict[str, Any] | None, str | None]:
            async with stage_semaphore:
                for attempt in range(1, retries + 1):
                    started = time.monotonic()
                    try:
                        payload = await asyncio.wait_for(fn(), timeout=timeout)
                        elapsed_ms = int((time.monotonic() - started) * 1000)
                        self._logger.info(
                            "Pipeline stage succeeded",
                            extra={
                                "event": "pipeline_stage_succeeded",
                                "stage": name,
                                "attempt": attempt,
                                "elapsed_ms": elapsed_ms,
                            },
                        )
                        return name, payload, None
                    except asyncio.TimeoutError:
                        self._logger.warning(
                            "Pipeline stage timed out",
                            extra={"event": "pipeline_stage_timeout", "stage": name, "attempt": attempt},
                        )
                        if attempt >= retries:
                            return name, None, "timed out"
                    except HTTPException as exc:
                        status = int(exc.status_code)
                        retryable = status >= 500
                        if attempt >= retries or not retryable:
                            return name, None, str(exc.detail)
                        await asyncio.sleep(retry_backoff * attempt)
                    except Exception as exc:  # noqa: BLE001
                        self._logger.exception(
                            "Pipeline stage failed",
                            extra={"event": "pipeline_stage_failed", "stage": name, "attempt": attempt},
                        )
                        if attempt >= retries:
                            return name, None, str(exc)
                    if attempt < retries:
                        await asyncio.sleep(retry_backoff * attempt)
            return name, None, "unknown failure"

        async def summary_task() -> dict[str, Any]:
            return await self._ollama_runtime_service.run(
                provider=job.provider,
                operation=lambda: self._summary_service.summarize(
                    user_id=job.user_id,
                    folder_name=job.folder_name,
                    file_name=job.file_name,
                    provider=job.provider,
                    model=job.model,
                    api_key=job.api_key,
                ),
            )

        async def flashcards_task() -> dict[str, Any]:
            return await self._ollama_runtime_service.run(
                provider=job.provider,
                operation=lambda: self._flashcard_service.generate(
                    user_id=job.user_id,
                    folder_name=job.folder_name,
                    file_name=job.file_name,
                    provider=job.provider,
                    model=job.model,
                    api_key=job.api_key,
                    count=job.flashcard_count,
                ),
            )

        async def visualization_task() -> dict[str, Any]:
            return await run_in_threadpool(
                self._visualization_service.visualize,
                user_id=job.user_id,
                folder_name=job.folder_name,
                file_name=job.file_name,
            )

        stages: list[tuple[str, Callable[[], Awaitable[dict[str, Any]]]]] = []
        if job.run_summary:
            stages.append(("summary", summary_task))
        if job.run_flashcards:
            stages.append(("flashcards", flashcards_task))
        if job.run_visualization:
            stages.append(("visualization", visualization_task))

        running = [asyncio.create_task(run_stage(stage_name, stage_fn), name=f"pipeline-stage-{stage_name}") for stage_name, stage_fn in stages]
        results: dict[str, Any] = {}
        errors: dict[str, str] = {}

        if job.fail_fast:
            pending = set(running)
            while pending:
                done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    stage_name, payload, error = await task
                    if error:
                        errors[stage_name] = error
                        for waiting in pending:
                            waiting.cancel()
                        await asyncio.gather(*pending, return_exceptions=True)
                        return {
                            "folder_name": job.folder_name,
                            "file_name": job.file_name,
                            "results": results,
                            "errors": errors,
                            "status": "partial_failed",
                        }
                    results[stage_name] = payload
        else:
            for stage_name, payload, error in await asyncio.gather(*running):
                if error:
                    errors[stage_name] = error
                else:
                    results[stage_name] = payload

        return {
            "folder_name": job.folder_name,
            "file_name": job.file_name,
            "results": results,
            "errors": errors,
            "status": "done" if not errors else "partial_failed",
        }

    async def status(self) -> dict[str, Any]:
        await self._ensure_workers()
        assert self._queue is not None
        settings = self._config_service.snapshot()
        async with self._lock:
            return {
                "queued": self._queue.qsize(),
                "active": self._active_jobs,
                "workers": len(self._workers),
                "queue_capacity": max(1, int(settings.pipeline_queue_maxsize)),
                "stage_max_concurrency": max(1, int(settings.pipeline_stage_max_concurrency)),
                "retry_attempts": max(1, int(settings.pipeline_retry_attempts)),
                "lightweight_mode": bool(settings.pipeline_lightweight_mode),
            }

    async def shutdown(self) -> None:
        async with self._lock:
            workers = list(self._workers)
            self._workers = []
        for worker in workers:
            worker.cancel()
        if workers:
            await asyncio.gather(*workers, return_exceptions=True)
