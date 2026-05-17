from pathlib import Path

import pytest

from app.core.config import AppSettings, RuntimeConfigService


def test_runtime_config_update_and_reload(tmp_path: Path):
    config_path = tmp_path / "runtime.json"
    service = RuntimeConfigService(
        AppSettings(config_store_path=str(config_path), config_admin_token="token-123")
    )

    updated = service.update({"rate_limit_requests_per_minute": 75, "estimates": {"translate_min_sec": 9}})
    assert updated.rate_limit_requests_per_minute == 75
    assert updated.estimates.translate_min_sec == 9
    assert config_path.exists()

    reloaded = service.reload()
    assert reloaded.rate_limit_requests_per_minute == 75
    assert reloaded.estimates.translate_min_sec == 9


def test_runtime_config_rejects_invalid_patch(tmp_path: Path):
    service = RuntimeConfigService(
        AppSettings(config_store_path=str(tmp_path / "runtime.json"), config_admin_token="token-123")
    )

    with pytest.raises(Exception):
        service.update({"rate_limit_requests_per_minute": "not-a-number"})


def test_runtime_config_reset_to_defaults(tmp_path: Path):
    service = RuntimeConfigService(
        AppSettings(config_store_path=str(tmp_path / "runtime.json"), config_admin_token="token-123")
    )
    service.update({"rate_limit_requests_per_minute": 77, "log_level": "DEBUG"})
    reset = service.reset_to_defaults()
    assert reset.rate_limit_requests_per_minute == 120
    assert reset.log_level == "INFO"
