from __future__ import annotations

import os

import pytest

from app.core.config import _apply_performance_tier, _detected_device_tier, AppSettings, _default_stt_provider_configs


def _make_settings(**kwargs) -> AppSettings:
    defaults = dict(
        performance_auto_tier=False,  # always use explicit tier in tests
        stt_providers=_default_stt_provider_configs(),
    )
    defaults.update(kwargs)
    return AppSettings(**defaults)


def test_detected_device_tier_returns_valid_tier():
    tier = _detected_device_tier()
    assert tier in {"low", "mid_low", "mid", "mid_high", "high"}


def test_mid_tier_defaults():
    settings = _make_settings(performance_device_tier="mid")
    settings = _apply_performance_tier(settings)
    assert settings.performance_device_tier == "mid"
    assert settings.pipeline_worker_count == 1
    assert settings.pipeline_queue_maxsize == 32
    assert settings.upload_chunk_size_mb == 2
    assert settings.processing_quality == "balanced"


def test_low_tier_disables_local_stt_providers():
    settings = _make_settings(performance_device_tier="low")
    settings = _apply_performance_tier(settings)
    assert settings.performance_device_tier == "low"
    assert settings.stt_providers["faster_whisper"]["enabled"] is False
    assert settings.stt_providers["whisper_cpp"]["enabled"] is False
    assert settings.stt_providers["local_transformer"]["enabled"] is False


def test_mid_low_tier_sets_base_model():
    settings = _make_settings(performance_device_tier="mid_low")
    settings = _apply_performance_tier(settings)
    assert settings.stt_providers["faster_whisper"]["model"] == "base"
    assert settings.stt_providers["faster_whisper"]["concurrency_limit"] == 1


def test_high_tier_increases_concurrency():
    settings = _make_settings(performance_device_tier="high")
    settings = _apply_performance_tier(settings)
    assert settings.pipeline_worker_count == 3
    assert settings.pipeline_queue_maxsize == 64
    assert settings.stt_providers["faster_whisper"]["concurrency_limit"] == 4


def test_auto_tier_overrides_provided_tier():
    settings = _make_settings(performance_device_tier="low", performance_auto_tier=True)
    settings = _apply_performance_tier(settings)
    detected = _detected_device_tier()
    assert settings.performance_device_tier == detected


def test_unknown_tier_falls_back_to_mid():
    settings = _make_settings(performance_device_tier="unknown_tier")
    settings = _apply_performance_tier(settings)
    # mid profile values
    assert settings.pipeline_queue_maxsize == 32
