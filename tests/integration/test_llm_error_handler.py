import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.llm_errors import LLMQuotaExceededError, LLMProviderError, llm_provider_error_to_response


def _make_app() -> FastAPI:
    app = FastAPI()

    @app.exception_handler(LLMProviderError)
    async def handle_llm_provider_error(_, exc: LLMProviderError):
        return llm_provider_error_to_response(exc)

    @app.get("/quota")
    async def quota():
        raise LLMQuotaExceededError(
            provider="gemini",
            model="gemini-2.0-flash",
            message="Gemini quota exceeded for model 'gemini-2.0-flash'.",
            retry_after_seconds=12,
            daily_limit_exhausted=False,
        )

    return app


@pytest.mark.asyncio
async def test_llm_quota_error_handler_returns_429_and_retry_after():
    app = _make_app()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/quota")

    assert response.status_code == 429
    assert response.headers["Retry-After"] == "12"
    assert response.json()["error_code"] == "llm_quota_exceeded"
    assert response.json()["provider"] == "gemini"
    assert response.json()["retry_after_seconds"] == 12
