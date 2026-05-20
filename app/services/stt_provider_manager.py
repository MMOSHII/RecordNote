from __future__ import annotations

import os
import time
from concurrent.futures import Future, ThreadPoolExecutor
from threading import Lock
from typing import Any, Dict, List, Optional

from app.core.config import RuntimeConfigService
from app.core.stt_errors import STTProviderError
from app.providers.stt import (
    BaseSTTProvider,
    FasterWhisperProvider,
    GoogleSttProvider,
    OpenAISttProvider,
    WhisperCppProvider,
    WhisperLocalTransformerProvider,
)


class STTProviderManager:
    def __init__(self, config_service: RuntimeConfigService):
        self._config_service = config_service
        self._providers: Dict[str, BaseSTTProvider] = {
            "openai": OpenAISttProvider(),
            "google": GoogleSttProvider(),
            "faster_whisper": FasterWhisperProvider(),
            "whisper_cpp": WhisperCppProvider(),
            "local_transformer": WhisperLocalTransformerProvider(),
        }
        self._executors: Dict[str, ThreadPoolExecutor] = {}
        self._executor_meta: Dict[str, int] = {}
        self._lock = Lock()

    def list_available(self) -> List[Dict[str, Any]]:
        out = []
        for name, provider in self._providers.items():
            out.append({"provider": name, "is_local": provider.is_local})
        return out

    def transcribe(self, *, audio_path: str, json_path: str, lang: Optional[str]) -> Dict[str, Any]:
        settings = self._config_service.snapshot()
        provider_order = self._resolve_provider_order(settings.stt_active_provider, settings.stt_fallback_providers)
        retry_attempts = max(0, int(settings.stt_retry_attempts))
        backoff = float(settings.stt_retry_backoff_seconds)

        errors: List[str] = []
        for provider_name in provider_order:
            provider = self._providers.get(provider_name)
            if not provider:
                continue
            cfg = self._provider_config(provider_name)
            if not cfg.get("enabled", True):
                continue

            for attempt in range(retry_attempts + 1):
                try:
                    result = self._execute_provider(
                        provider=provider,
                        provider_name=provider_name,
                        config=cfg,
                        audio_path=audio_path,
                        json_path=json_path,
                        lang=lang,
                    )
                    return {
                        "provider": provider_name,
                        "attempt": attempt + 1,
                        "fallback_used": provider_name != settings.stt_active_provider,
                        **result,
                    }
                except STTProviderError as exc:
                    errors.append(f"{provider_name}: {exc.message}")
                    if not exc.retryable:
                        break
                    if attempt < retry_attempts:
                        time.sleep(backoff)

        raise STTProviderError(
            provider=settings.stt_active_provider,
            message="All STT providers failed. " + " | ".join(errors[-6:]),
            status_code=502,
        )

    def health(self) -> List[Dict[str, Any]]:
        items: List[Dict[str, Any]] = []
        for name, provider in self._providers.items():
            cfg = self._provider_config(name)
            enabled = bool(cfg.get("enabled", True))
            if not enabled:
                items.append(
                    {
                        "provider": name,
                        "status": "disabled",
                        "message": "Provider disabled",
                        "is_local": provider.is_local,
                    }
                )
                continue
            try:
                ok, message = provider.healthcheck(config=cfg)
                items.append(
                    {
                        "provider": name,
                        "status": "healthy" if ok else "unhealthy",
                        "message": message,
                        "is_local": provider.is_local,
                    }
                )
            except Exception as exc:
                items.append(
                    {
                        "provider": name,
                        "status": "unhealthy",
                        "message": str(exc),
                        "is_local": provider.is_local,
                    }
                )
        return items

    def test_provider(self, provider_name: str) -> Dict[str, Any]:
        provider_name = (provider_name or "").strip().lower()
        provider = self._providers.get(provider_name)
        if not provider:
            raise STTProviderError(provider=provider_name or "unknown", message="Unknown STT provider.", status_code=404, retryable=False)
        cfg = self._provider_config(provider_name)
        ok, message = provider.healthcheck(config=cfg)
        return {
            "provider": provider_name,
            "ok": bool(ok),
            "message": message,
            "is_local": provider.is_local,
        }

    def _provider_config(self, provider_name: str) -> Dict[str, Any]:
        settings = self._config_service.snapshot()
        cfg = dict(settings.stt_providers.get(provider_name, {}))
        if not cfg.get("api_key") and cfg.get("api_key_env"):
            cfg["api_key"] = os.getenv(cfg["api_key_env"])
        cfg.setdefault("timeout_seconds", settings.stt_request_timeout_seconds)
        cfg.setdefault("concurrency_limit", 1)
        cfg.setdefault("enabled", True)
        cfg.setdefault("priority", 100)
        return cfg

    def _resolve_provider_order(self, active: str, fallbacks: List[str]) -> List[str]:
        names = [active, *fallbacks]
        seen = set()
        ordered = []
        for name in names:
            key = (name or "").strip().lower()
            if not key or key in seen:
                continue
            seen.add(key)
            ordered.append(key)
        if not ordered:
            ordered = ["faster_whisper"]
        return ordered

    def _execute_provider(
        self,
        *,
        provider: BaseSTTProvider,
        provider_name: str,
        config: Dict[str, Any],
        audio_path: str,
        json_path: str,
        lang: Optional[str],
    ) -> Dict[str, Any]:
        timeout = int(config.get("timeout_seconds") or 300)
        if provider.is_local:
            executor = self._executor_for(provider_name, int(config.get("concurrency_limit") or 1))
            future: Future = executor.submit(
                provider.transcribe,
                audio_path=audio_path,
                json_path=json_path,
                lang=lang,
                config=config,
            )
            try:
                return future.result(timeout=timeout)
            except TimeoutError as exc:
                future.cancel()
                raise STTProviderError(provider=provider_name, message=f"{provider_name} timed out after {timeout}s") from exc
            except STTProviderError:
                raise
            except Exception as exc:
                raise STTProviderError(provider=provider_name, message=str(exc)) from exc

        try:
            return provider.transcribe(audio_path=audio_path, json_path=json_path, lang=lang, config=config)
        except STTProviderError:
            raise
        except Exception as exc:
            raise STTProviderError(provider=provider_name, message=str(exc)) from exc

    def _executor_for(self, provider_name: str, concurrency_limit: int) -> ThreadPoolExecutor:
        workers = max(1, min(16, int(concurrency_limit)))
        with self._lock:
            current = self._executors.get(provider_name)
            current_workers = self._executor_meta.get(provider_name)
            if current and current_workers == workers:
                return current
            if current:
                current.shutdown(wait=False, cancel_futures=False)
            executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix=f"stt-{provider_name}")
            self._executors[provider_name] = executor
            self._executor_meta[provider_name] = workers
            return executor
