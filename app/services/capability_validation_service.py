from __future__ import annotations

import os
from typing import Any, Dict, List

from app.core.config import RuntimeConfigService
from app.services.model_registry_service import ModelRegistryService
from app.services.processing_lock_service import ProcessingLockService
from app.services.stt_provider_manager import STTProviderManager


class CapabilityValidationService:
    def __init__(
        self,
        *,
        config_service: RuntimeConfigService,
        stt_provider_manager: STTProviderManager,
        model_registry_service: ModelRegistryService,
        processing_lock_service: ProcessingLockService,
    ) -> None:
        self._config_service = config_service
        self._stt_provider_manager = stt_provider_manager
        self._model_registry_service = model_registry_service
        self._processing_lock_service = processing_lock_service

    def validate(self, *, user_id: str) -> Dict[str, Any]:
        settings = self._config_service.snapshot()
        checks: List[Dict[str, Any]] = []

        stt_health = self._stt_provider_manager.health()
        active_status = next(
            (item for item in stt_health if item.get("provider") == settings.stt_active_provider),
            None,
        )
        stt_ok = bool(active_status and active_status.get("status") == "healthy")
        checks.append(
            {
                "name": "stt_active_provider",
                "ok": stt_ok,
                "message": "ok" if stt_ok else f"STT provider '{settings.stt_active_provider}' is not ready.",
            }
        )

        openai_key = (
            os.getenv("OPENAI_API_KEY")
            or settings.stt_providers.get("openai", {}).get("api_key")
            or settings.llm_api_key
        )
        google_key = (
            os.getenv("GOOGLE_API_KEY")
            or os.getenv("GOOGLE_SPEECH_API_KEY")
            or settings.stt_providers.get("google", {}).get("api_key")
        )
        checks.append(
            {
                "name": "openai_api",
                "ok": bool(openai_key),
                "message": "ok" if openai_key else "OpenAI API key is not configured.",
            }
        )
        checks.append(
            {
                "name": "google_api",
                "ok": bool(google_key),
                "message": "ok" if google_key else "Google API key is not configured.",
            }
        )

        local_checks = self._model_registry_service.validate_local_models(settings)
        checks.extend(local_checks)
        lock_status = self._processing_lock_service.status(user_id=user_id)

        # Only the active STT provider health and any failed local-model required checks are blocking.
        # Missing cloud API keys are informational (app works with local providers).
        critical_names = {"stt_active_provider"}
        critical_names.update(c["name"] for c in local_checks if not c.get("ok"))
        ready = all(
            bool(item.get("ok"))
            for item in checks
            if item.get("name") in critical_names
        )
        return {
            "ready": ready,
            "checks": checks,
            "stt_health": stt_health,
            "processing_lock": lock_status,
            "device_profile": {
                "tier": settings.performance_device_tier,
                "chunk_size_mb": settings.upload_chunk_size_mb,
                "quality": settings.processing_quality,
            },
            "model_registry": self._model_registry_service.resolve_registry(settings),
        }

