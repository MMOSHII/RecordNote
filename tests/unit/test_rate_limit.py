from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.core.config import AppSettings, RuntimeConfigService
from app.core.rate_limit import InMemoryRateLimiter


def _make_request(path: str, host: str = "127.0.0.1", method: str = "GET"):
    return SimpleNamespace(
        url=SimpleNamespace(path=path),
        client=SimpleNamespace(host=host),
        method=method,
    )


@pytest.mark.asyncio
async def test_rate_limit_enforced_on_non_exempt_paths(tmp_path):
    limiter = InMemoryRateLimiter(
        RuntimeConfigService(
            AppSettings(
                config_store_path=str(tmp_path / "runtime.json"),
                rate_limit_requests_per_minute=1,
            )
        )
    )

    await limiter.enforce(_make_request("/api/v1/history"))
    with pytest.raises(HTTPException) as exc:
        await limiter.enforce(_make_request("/api/v1/history"))
    assert exc.value.status_code == 429


@pytest.mark.asyncio
async def test_rate_limit_skips_upload_chunk_and_status_paths(tmp_path):
    limiter = InMemoryRateLimiter(
        RuntimeConfigService(
            AppSettings(
                config_store_path=str(tmp_path / "runtime.json"),
                rate_limit_requests_per_minute=1,
            )
        )
    )

    for _ in range(10):
        await limiter.enforce(_make_request("/api/v1/upload/chunk"))
        await limiter.enforce(_make_request("/api/v1/upload/status/up_123"))


@pytest.mark.asyncio
async def test_rate_limit_skips_options_requests(tmp_path):
    limiter = InMemoryRateLimiter(
        RuntimeConfigService(
            AppSettings(
                config_store_path=str(tmp_path / "runtime.json"),
                rate_limit_requests_per_minute=1,
            )
        )
    )

    for _ in range(10):
        await limiter.enforce(_make_request("/api/v1/capabilities/validate", method="OPTIONS"))
