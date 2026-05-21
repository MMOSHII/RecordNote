from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from app.core.config import AppSettings, _default_stt_provider_configs
from app.services.model_registry_service import ModelRegistryService


def _make_settings(**kwargs) -> AppSettings:
    defaults = dict(stt_providers=_default_stt_provider_configs())
    defaults.update(kwargs)
    return AppSettings(**defaults)


def test_resolve_registry_contains_expected_keys():
    svc = ModelRegistryService()
    settings = _make_settings()
    registry = svc.resolve_registry(settings)
    assert "root" in registry
    assert "faster_whisper_dir" in registry
    assert "whisper_cpp_model" in registry
    assert "llama_cpp_model" in registry
    assert "translator_dir" in registry


def test_validate_local_models_all_ok_when_no_local_providers(tmp_path):
    svc = ModelRegistryService()
    settings = _make_settings(
        llm_provider="ollama",
        stt_providers={
            **_default_stt_provider_configs(),
            "whisper_cpp": {"enabled": False, "model": ""},
        },
    )
    checks = svc.validate_local_models(settings)
    # No local providers enabled → no checks generated
    assert all(c["ok"] for c in checks)


def test_validate_local_models_whisper_cpp_missing(tmp_path):
    svc = ModelRegistryService()
    settings = _make_settings(
        stt_providers={
            **_default_stt_provider_configs(),
            "whisper_cpp": {"enabled": True, "model": str(tmp_path / "nonexistent.bin")},
        },
    )
    checks = svc.validate_local_models(settings)
    whisper_check = next((c for c in checks if c["name"] == "whisper_cpp_model"), None)
    assert whisper_check is not None
    assert whisper_check["ok"] is False


def test_validate_local_models_whisper_cpp_present(tmp_path):
    model_file = tmp_path / "ggml-model.bin"
    model_file.write_bytes(b"fake")
    svc = ModelRegistryService()
    settings = _make_settings(
        stt_providers={
            **_default_stt_provider_configs(),
            "whisper_cpp": {"enabled": True, "model": str(model_file)},
        },
    )
    checks = svc.validate_local_models(settings)
    whisper_check = next((c for c in checks if c["name"] == "whisper_cpp_model"), None)
    assert whisper_check is not None
    assert whisper_check["ok"] is True


def test_validate_local_models_llama_cpp_missing():
    svc = ModelRegistryService()
    settings = _make_settings(
        llm_provider="llamacpp",
        llm_model="/nonexistent/model.gguf",
    )
    checks = svc.validate_local_models(settings)
    llama_check = next((c for c in checks if c["name"] == "llama_cpp_model"), None)
    assert llama_check is not None
    assert llama_check["ok"] is False
