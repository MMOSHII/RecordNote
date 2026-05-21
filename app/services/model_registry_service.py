from __future__ import annotations

import os
from typing import Any, Dict, List

from app.core.config import AppSettings


class ModelRegistryService:
    def resolve_registry(self, settings: AppSettings) -> Dict[str, str]:
        root = os.path.abspath(os.getenv("MODEL_REGISTRY_ROOT", "models"))
        whisper_cpp_model = settings.stt_providers.get("whisper_cpp", {}).get("model", "") or os.getenv(
            "STT_PROVIDER_WHISPER_CPP_MODEL", ""
        )
        llama_cpp_model = settings.llm_model if settings.llm_provider in {"llama_cpp", "llamacpp"} else ""
        if not llama_cpp_model:
            llama_cpp_model = os.getenv("LLAMA_CPP_MODEL_PATH", "")
        return {
            "root": root,
            "faster_whisper_dir": os.path.abspath(
                os.getenv("STT_PROVIDER_FASTER_WHISPER_MODEL_DIR", os.path.join(root, "faster-whisper"))
            ),
            "whisper_cpp_model": os.path.abspath(whisper_cpp_model) if whisper_cpp_model else "",
            "llama_cpp_model": os.path.abspath(llama_cpp_model) if llama_cpp_model else "",
            "translator_dir": os.path.abspath(
                os.getenv("NLLB_MODEL_DIR", os.path.join(root, "nllb-200-distilled-600M"))
            ),
        }

    def validate_local_models(self, settings: AppSettings) -> List[Dict[str, Any]]:
        registry = self.resolve_registry(settings)
        checks: List[Dict[str, Any]] = []
        local_enabled = []
        for name, cfg in (settings.stt_providers or {}).items():
            if name in {"faster_whisper", "whisper_cpp", "local_transformer"} and bool(cfg.get("enabled", True)):
                local_enabled.append(name)

        if "whisper_cpp" in local_enabled:
            path = registry["whisper_cpp_model"]
            checks.append(
                {
                    "name": "whisper_cpp_model",
                    "path": path,
                    "ok": bool(path) and os.path.exists(path),
                    "message": "whisper.cpp model path is missing or does not exist."
                    if (not path or not os.path.exists(path))
                    else "ok",
                }
            )

        if settings.llm_provider in {"llama_cpp", "llamacpp"}:
            path = registry["llama_cpp_model"]
            checks.append(
                {
                    "name": "llama_cpp_model",
                    "path": path,
                    "ok": bool(path) and os.path.exists(path),
                    "message": "llama.cpp model path is missing or does not exist."
                    if (not path or not os.path.exists(path))
                    else "ok",
                }
            )

        return checks

