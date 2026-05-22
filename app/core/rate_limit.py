from __future__ import annotations

import time
from collections import defaultdict, deque
from threading import RLock

from fastapi import HTTPException, Request

from app.core.config import RuntimeConfigService


class InMemoryRateLimiter:
    _EXEMPT_PATH_PREFIXES = (
        "/api/v1/health",
        "/api/v1/upload/chunk",
        "/api/v1/upload/status/",
    )

    def __init__(self, config_service: RuntimeConfigService):
        self._config_service = config_service
        self._lock = RLock()
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    async def enforce(self, request: Request) -> None:
        settings = self._config_service.snapshot()
        if not settings.rate_limit_enabled:
            return
        if request.method.upper() == "OPTIONS":
            return
        if self._is_exempt_path(request.url.path):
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

    def _is_exempt_path(self, path: str) -> bool:
        return any(path.startswith(prefix) for prefix in self._EXEMPT_PATH_PREFIXES)
