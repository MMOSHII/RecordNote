from __future__ import annotations

import time
from collections import defaultdict, deque
from threading import RLock

from fastapi import HTTPException, Request

from app.core.config import RuntimeConfigService


class InMemoryRateLimiter:
    def __init__(self, config_service: RuntimeConfigService):
        self._config_service = config_service
        self._lock = RLock()
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    async def enforce(self, request: Request) -> None:
        settings = self._config_service.snapshot()
        if not settings.rate_limit_enabled:
            return

        limit = settings.rate_limit_requests_per_minute
        now = time.time()
        window_start = now - 60
        client = request.client.host if request.client else "unknown"

        with self._lock:
            queue = self._hits[client]
            while queue and queue[0] < window_start:
                queue.popleft()
            if len(queue) >= limit:
                raise HTTPException(status_code=429, detail="Rate limit exceeded.")
            queue.append(now)
