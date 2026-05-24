from __future__ import annotations

import contextlib
import logging
import warnings

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from app import auth
from app.api.dependencies import get_auth_service, get_model_registry_service
from app.api.routes import ALL_ROUTERS
from app.core.cors import build_cors_config
from app.core.dependencies import get_config_service, get_rate_limiter
from app.core.llm_errors import LLMProviderError, llm_provider_error_to_response
from app.core.logging import configure_logging, request_tracing_middleware
from app.core.security_exceptions import SecurityValidationError
from app.core.stt_errors import STTProviderError, stt_provider_error_to_response

_CONFIG_SERVICE = get_config_service()
_RATE_LIMITER = get_rate_limiter()
_SETTINGS = _CONFIG_SERVICE.snapshot()
configure_logging(_SETTINGS)
logger = logging.getLogger(__name__)


@contextlib.asynccontextmanager
async def lifespan(_: FastAPI):
    settings = _CONFIG_SERVICE.snapshot()
    configure_logging(settings)
    await auth.init_db()
    auth_service = get_auth_service()
    auth_service.refresh_runtime()
    if not settings.google_client_id:
        warnings.warn(
            "VITE_GOOGLE_CLIENT_ID / GOOGLE_CLIENT_ID is not set. Google Sign-In will be unavailable.",
            stacklevel=1,
        )
    token_count = auth_service.configured_api_token_count()
    if token_count:
        print(f"[INFO] {token_count} static API token(s) configured.", flush=True)
    model_registry = get_model_registry_service()
    missing_local_models = [check for check in model_registry.validate_local_models(settings) if not check.get("ok")]
    if missing_local_models:
        warnings.warn(
            "Some local model paths are not available: "
            + ", ".join(f"{item.get('name')} ({item.get('path')})" for item in missing_local_models),
            stacklevel=1,
        )
    yield


app = FastAPI(
    title="Audio Processing API",
    description=(
        "Modular API for transcribing, summarizing, and visualizing audio. "
        "Supports Google OAuth, email/password, and static API token authentication."
    ),
    lifespan=lifespan,
)


@app.exception_handler(LLMProviderError)
async def handle_llm_provider_error(_: Request, exc: LLMProviderError):
    return llm_provider_error_to_response(exc)


@app.exception_handler(SecurityValidationError)
async def handle_security_validation_error(_: Request, exc: SecurityValidationError):
    return JSONResponse(status_code=exc.status_code, content=exc.to_payload())


@app.exception_handler(STTProviderError)
async def handle_stt_provider_error(_: Request, exc: STTProviderError):
    return stt_provider_error_to_response(exc)


app.add_middleware(
    CORSMiddleware,
    **build_cors_config(_CONFIG_SERVICE.snapshot(), logger),
)
app.add_middleware(GZipMiddleware, minimum_size=1024)


@app.middleware("http")
async def add_api_security_headers(request: Request, call_next):
    try:
        await _RATE_LIMITER.enforce(request)
    except HTTPException as exc:
        response = JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
        if request.url.path.startswith("/api/"):
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["Referrer-Policy"] = "no-referrer"
            response.headers["Cache-Control"] = "no-store"
            response.headers["Pragma"] = "no-cache"
            response.headers["X-Frame-Options"] = "DENY"
            response.headers["Permissions-Policy"] = "geolocation=(), microphone=()"
        return response
    response = await request_tracing_middleware(request, call_next)
    if request.url.path.startswith("/api/"):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        response.headers["Pragma"] = "no-cache"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=()"
    return response


for router in ALL_ROUTERS:
    app.include_router(router)
