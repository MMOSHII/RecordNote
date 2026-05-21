from __future__ import annotations

import json
from pathlib import Path

from app.core.config import AppSettings, RuntimeConfigService
from app.core.stt_errors import STTProviderError
from app.providers.stt.base_stt_provider import BaseSTTProvider
from app.services.stt_provider_manager import STTProviderManager


class _FailingProvider(BaseSTTProvider):
    name = "fail"

    def transcribe(self, *, audio_path: str, json_path: str, lang: str | None, config: dict):
        raise STTProviderError(provider="fail", message="failed")


class _WorkingProvider(BaseSTTProvider):
    name = "ok"

    def transcribe(self, *, audio_path: str, json_path: str, lang: str | None, config: dict):
        Path(json_path).write_text(json.dumps([{"speaker": 0, "text": "hello"}]), encoding="utf-8")
        return {"provider": "ok"}


def test_stt_provider_manager_fallback(tmp_path: Path):
    service = RuntimeConfigService(
        AppSettings(
            config_store_path=str(tmp_path / "runtime.json"),
            config_admin_token="token",
            stt_active_provider="primary",
            stt_fallback_providers=["secondary"],
            stt_providers={
                "primary": {"enabled": True, "timeout_seconds": 5, "concurrency_limit": 1},
                "secondary": {"enabled": True, "timeout_seconds": 5, "concurrency_limit": 1},
            },
        )
    )
    manager = STTProviderManager(service)
    manager._providers = {"primary": _FailingProvider(), "secondary": _WorkingProvider()}  # type: ignore[attr-defined]

    out_json = str(tmp_path / "out.json")
    result = manager.transcribe(audio_path="/tmp/audio.wav", json_path=out_json, lang="en")

    assert result["provider"] == "secondary"
    assert result["fallback_used"] is True
    assert Path(out_json).exists()


def test_stt_provider_manager_all_failed(tmp_path: Path):
    service = RuntimeConfigService(
        AppSettings(
            config_store_path=str(tmp_path / "runtime.json"),
            config_admin_token="token",
            stt_active_provider="primary",
            stt_fallback_providers=[],
            stt_providers={"primary": {"enabled": True, "timeout_seconds": 5, "concurrency_limit": 1}},
        )
    )
    manager = STTProviderManager(service)
    manager._providers = {"primary": _FailingProvider()}  # type: ignore[attr-defined]

    try:
        manager.transcribe(audio_path="/tmp/audio.wav", json_path=str(tmp_path / "x.json"), lang="en")
        assert False, "Expected STTProviderError"
    except STTProviderError as exc:
        assert "All STT providers failed" in exc.message
