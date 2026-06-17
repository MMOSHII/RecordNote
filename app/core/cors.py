from __future__ import annotations

import logging
from typing import Any, Dict

from app.core.config import AppSettings


_COMMON_HTTP_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
_DEFAULT_DEV_CORS_ORIGINS = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:4173",
    "http://127.0.0.1:4173",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]


def build_cors_config(settings: AppSettings, logger: logging.Logger) -> Dict[str, Any]:
    app_env = settings.app_env
    is_production = app_env in {"production", "prod"}

    try:
        origins = settings.cors_allow_origins or ([] if is_production else _DEFAULT_DEV_CORS_ORIGINS)
        allow_credentials = settings.cors_allow_credentials
        allow_methods = settings.cors_allow_methods
        allow_headers = settings.cors_allow_headers
        expose_headers = settings.cors_expose_headers
        max_age = settings.cors_max_age
        if max_age < 0:
            raise ValueError("CORS_MAX_AGE must be >= 0.")

        if not any(method.upper() == "OPTIONS" for method in allow_methods):
            allow_methods.append("OPTIONS")

        if "*" in origins:
            if is_production:
                raise ValueError("CORS_ALLOW_ORIGINS cannot include '*' in production.")
            if allow_credentials:
                raise ValueError(
                    "CORS_ALLOW_ORIGINS='*' cannot be used when CORS_ALLOW_CREDENTIALS=true."
                )

        if not origins:
            logger.warning(
                "CORS is enabled with no allowed origins; browser cross-origin requests will be blocked."
            )

        return {
            "allow_origins": origins,
            "allow_credentials": allow_credentials,
            "allow_methods": allow_methods,
            "allow_headers": allow_headers,
            "expose_headers": expose_headers,
            "max_age": max_age,
        }
    except Exception as exc:
        if is_production:
            raise RuntimeError(f"Invalid production CORS configuration: {exc}") from exc

        logger.warning(
            "Invalid CORS configuration (%s). Falling back to safe development defaults.",
            exc,
        )
        return {
            "allow_origins": _DEFAULT_DEV_CORS_ORIGINS,
            "allow_credentials": True,
            "allow_methods": _COMMON_HTTP_METHODS,
            "allow_headers": ["Authorization", "Content-Type", "Accept", "Origin", "X-Requested-With"],
            "expose_headers": [],
            "max_age": 600,
        }
