from __future__ import annotations

from app.core.config import RuntimeConfigService
from app.core.rate_limit import InMemoryRateLimiter


_config_service = RuntimeConfigService.from_sources()
_rate_limiter = InMemoryRateLimiter(_config_service)


def get_config_service() -> RuntimeConfigService:
    return _config_service


def get_rate_limiter() -> InMemoryRateLimiter:
    return _rate_limiter
