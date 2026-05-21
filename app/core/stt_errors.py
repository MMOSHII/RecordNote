from __future__ import annotations

from dataclasses import dataclass

from fastapi.responses import JSONResponse


@dataclass(slots=True)
class STTProviderError(Exception):
    provider: str
    message: str
    status_code: int = 502
    retryable: bool = True

    def __str__(self) -> str:
        return self.message


def stt_provider_error_to_response(exc: STTProviderError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "detail": exc.message,
            "error_code": "stt_provider_error",
            "provider": exc.provider,
            "retryable": exc.retryable,
        },
    )
