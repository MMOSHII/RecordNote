from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Iterable, List

from app.core.config import AppSettings
from app.startup.diagnostics import StartupLogger


def ensure_env_file(repo_root: Path, logger: StartupLogger) -> Path:
    env_path = repo_root / ".env"
    if env_path.exists():
        logger.info("Environment file detected", path=str(env_path))
        return env_path

    template = repo_root / ".env.example"
    if template.exists():
        shutil.copyfile(template, env_path)
        logger.success("Environment file created from template", path=str(env_path))
    else:
        env_path.write_text("APP_ENV=development\nBASE_DIR=Data\n", encoding="utf-8")
        logger.success("Environment file created with defaults", path=str(env_path))
    return env_path


def required_directories(settings: AppSettings, repo_root: Path) -> List[Path]:
    base_dir = Path(settings.base_dir)
    if not base_dir.is_absolute():
        base_dir = repo_root / base_dir

    explicit_log_dir = Path(settings.log_file_path).parent
    if not explicit_log_dir.is_absolute():
        explicit_log_dir = repo_root / explicit_log_dir

    auth_db_parent = Path(settings.auth_db_path).parent
    if not auth_db_parent.is_absolute():
        auth_db_parent = repo_root / auth_db_parent

    return [
        base_dir,
        base_dir / "uploads",
        base_dir / "temp",
        base_dir / "cache",
        repo_root / "models",
        explicit_log_dir,
        repo_root / "config",
        auth_db_parent,
    ]


def ensure_directories(paths: Iterable[Path], logger: StartupLogger) -> list[Path]:
    created: list[Path] = []
    for path in paths:
        path.mkdir(parents=True, exist_ok=True)
        created.append(path)
    logger.success("Required directories verified", count=len(created))
    return created


def validate_writable(paths: Iterable[Path]) -> list[str]:
    errors: list[str] = []
    for path in paths:
        if not os.access(path, os.W_OK):
            errors.append(f"Directory not writable: {path}")
    return errors
