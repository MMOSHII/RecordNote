from __future__ import annotations

import socket
from pathlib import Path

from app.core.config import AppSettings
from app.startup.dependency_checker import port_available, validate_startup_dependencies
from app.startup.diagnostics import StartupLogger
from app.startup.env_validator import ensure_env_file
from app.startup.model_detector import auto_register_models, detect_local_models


def test_ensure_env_file_creates_from_template(tmp_path: Path):
    (tmp_path / ".env.example").write_text("APP_ENV=development\n", encoding="utf-8")
    logger = StartupLogger()

    env_path = ensure_env_file(tmp_path, logger)

    assert env_path.exists()
    assert "APP_ENV=development" in env_path.read_text(encoding="utf-8")


def test_detect_local_models_and_autoregister(tmp_path: Path):
    model_root = tmp_path / "models"
    model_root.mkdir(parents=True, exist_ok=True)

    gguf = model_root / "demo.gguf"
    gguf.write_text("x", encoding="utf-8")

    fw_dir = model_root / "faster-whisper-small"
    fw_dir.mkdir(parents=True, exist_ok=True)

    emb_dir = model_root / "embeddings" / "mini"
    emb_dir.mkdir(parents=True, exist_ok=True)
    (emb_dir / "config.json").write_text("{}", encoding="utf-8")
    (emb_dir / "tokenizer.json").write_text("{}", encoding="utf-8")

    env_path = tmp_path / ".env"
    env_path.write_text("APP_ENV=development\n", encoding="utf-8")

    discovered = detect_local_models(model_root)
    updates = auto_register_models(env_path=env_path, discovered=discovered)

    assert discovered["gguf"]
    assert discovered["faster_whisper"]
    assert discovered["embeddings"]
    assert "LLAMA_CPP_MODEL_PATH" in updates


def test_validate_startup_dependencies_has_python_check():
    settings = AppSettings()
    checks = validate_startup_dependencies(settings=settings, require_frontend=False, require_backend=False)
    names = {item.name for item in checks}
    assert "python_version" in names


def test_port_available_detects_conflict():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    try:
        assert not port_available("127.0.0.1", port)
    finally:
        sock.close()
    assert port_available("127.0.0.1", port)
