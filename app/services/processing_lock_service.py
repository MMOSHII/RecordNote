from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Dict, Optional, TypeVar

from fastapi import HTTPException

T = TypeVar("T")


@dataclass
class _UserProcessingLock:
    job_type: str
    acquired_at: float


class ProcessingLockService:
    def __init__(self, *, stale_after_seconds: int = 60 * 60 * 2) -> None:
        self._stale_after_seconds = max(60, int(stale_after_seconds))
        self._locks: Dict[str, _UserProcessingLock] = {}
        self._guard = threading.RLock()

    def _clear_stale_locked(self) -> None:
        now = time.monotonic()
        stale = [
            user_id
            for user_id, lock in self._locks.items()
            if (now - lock.acquired_at) > self._stale_after_seconds
        ]
        for user_id in stale:
            self._locks.pop(user_id, None)

    def acquire(self, *, user_id: str, job_type: str) -> None:
        with self._guard:
            self._clear_stale_locked()
            existing = self._locks.get(user_id)
            if existing is not None:
                raise HTTPException(
                    status_code=409,
                    detail=f"Another processing task is already running ({existing.job_type}). Please wait.",
                )
            self._locks[user_id] = _UserProcessingLock(job_type=job_type, acquired_at=time.monotonic())

    def release(self, *, user_id: str) -> None:
        with self._guard:
            self._locks.pop(user_id, None)

    def status(self, *, user_id: str) -> dict[str, Any]:
        with self._guard:
            self._clear_stale_locked()
            current = self._locks.get(user_id)
            if current is None:
                return {"locked": False, "job_type": None}
            return {"locked": True, "job_type": current.job_type}

    async def run_with_lock(
        self,
        *,
        user_id: str,
        job_type: str,
        operation: Callable[[], Awaitable[T]],
    ) -> T:
        self.acquire(user_id=user_id, job_type=job_type)
        try:
            return await operation()
        finally:
            self.release(user_id=user_id)

