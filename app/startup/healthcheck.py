from __future__ import annotations

import asyncio
import shutil
from pathlib import Path
from typing import Any, Dict

from app.core.database import AuthDatabase
from app.services.model_registry_service import ModelRegistryService
from app.services.stt_provider_manager import STTProviderManager
from app.core.config import RuntimeConfigService


def _init_db(db_path: str) -> tuple[bool, str]:
    try:
        asyncio.run(AuthDatabase(db_path).init())
        return True, "ok"
    except Exception as exc:
        return False, str(exc)


def run_healthcheck(config_service: RuntimeConfigService) -> Dict[str, Any]:
    settings = config_service.snapshot()

    db_ok, db_msg = _init_db(settings.auth_db_path)

    model_registry = ModelRegistryService()
    model_checks = model_registry.validate_local_models(settings)

    try:
        stt_health = STTProviderManager(config_service).health()
        active = next((item for item in stt_health if item.get("provider") == settings.stt_active_provider), None)
        active_ok = bool(active and active.get("status") == "healthy")
    except Exception as exc:
        stt_health = [
            {
                "provider": settings.stt_active_provider,
                "status": "unhealthy",
                "message": str(exc),
                "is_local": None,
            }
        ]
        active = stt_health[0]
        active_ok = False

    ffmpeg_ok = bool(shutil.which("ffmpeg"))

    writable_paths = [
        Path(settings.base_dir),
        Path(settings.log_file_path).parent,
        Path(settings.auth_db_path).parent,
    ]
    writable_ok = all(path.exists() and path.is_dir() and path.stat() for path in writable_paths)

    checks = {
        "db": {"ok": db_ok, "message": db_msg},
        "ffmpeg": {"ok": ffmpeg_ok, "message": "ok" if ffmpeg_ok else "ffmpeg not found"},
        "stt_active_provider": {
            "ok": active_ok,
            "message": (active or {}).get("message", "active provider unavailable"),
        },
        "models": {"ok": all(item.get("ok", False) for item in model_checks) if model_checks else True, "checks": model_checks},
        "writable_directories": {"ok": writable_ok},
    }

    ready = all(check.get("ok", False) for check in checks.values())
    return {
        "ready": ready,
        "checks": checks,
        "stt_health": stt_health,
        "model_registry": model_registry.resolve_registry(settings),
    }
