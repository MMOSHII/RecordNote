from __future__ import annotations

import importlib.util
import shutil
import socket
import sys
from dataclasses import dataclass
from typing import Iterable, List

from app.core.config import AppSettings


@dataclass
class DependencyIssue:
    name: str
    ok: bool
    message: str
    fix: str | None = None
    blocking: bool = True


def _package_installed(module_name: str) -> bool:
    return importlib.util.find_spec(module_name) is not None


def check_python_version(minimum: tuple[int, int] = (3, 10)) -> DependencyIssue:
    current = sys.version_info
    ok = (current.major, current.minor) >= minimum
    return DependencyIssue(
        name="python_version",
        ok=ok,
        message=f"Python {current.major}.{current.minor}",
        fix=f"Install Python {minimum[0]}.{minimum[1]}+" if not ok else None,
        blocking=True,
    )


def check_python_packages(modules: Iterable[str]) -> List[DependencyIssue]:
    checks: List[DependencyIssue] = []
    for module in modules:
        ok = _package_installed(module)
        checks.append(
            DependencyIssue(
                name=f"python:{module}",
                ok=ok,
                message="installed" if ok else "missing",
                fix=f"pip install {module}" if not ok else None,
                blocking=True,
            )
        )
    return checks


def check_command(name: str, *, blocking: bool, fix: str) -> DependencyIssue:
    found = shutil.which(name)
    return DependencyIssue(
        name=f"command:{name}",
        ok=bool(found),
        message=found or "not found",
        fix=fix if not found else None,
        blocking=blocking,
    )


def port_available(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((host, port))
            return True
        except OSError:
            return False


def validate_startup_dependencies(
    *,
    settings: AppSettings,
    require_frontend: bool,
    require_backend: bool,
) -> list[DependencyIssue]:
    checks: list[DependencyIssue] = [check_python_version()]
    checks.extend(check_python_packages(["fastapi", "uvicorn", "dotenv", "pydantic", "aiosqlite"]))

    if require_backend:
        checks.append(
            check_command(
                "ffmpeg",
                blocking=True,
                fix="Install ffmpeg (Ubuntu/WSL: sudo apt install ffmpeg)",
            )
        )

    if require_frontend:
        checks.append(
            check_command("node", blocking=True, fix="Install Node.js LTS (https://nodejs.org/)"),
        )
        checks.append(
            check_command("npm", blocking=True, fix="Install npm with Node.js"),
        )

    checks.append(
        check_command(
            "ollama",
            blocking=False,
            fix="Install Ollama if you want local Ollama inference",
        )
    )

    if settings.llm_provider in {"llama_cpp", "llamacpp"}:
        checks.append(
            check_command(
                "llama-cli",
                blocking=False,
                fix="Install llama.cpp CLI tools if using llama.cpp provider",
            )
        )

    if settings.stt_active_provider == "whisper_cpp":
        checks.append(
            check_command(
                "whisper-cli",
                blocking=False,
                fix="Install whisper.cpp CLI or set WHISPER_CPP_EXECUTABLE",
            )
        )

    if settings.stt_active_provider == "faster_whisper":
        fw = _package_installed("faster_whisper")
        checks.append(
            DependencyIssue(
                name="python:faster_whisper",
                ok=fw,
                message="installed" if fw else "missing",
                fix="pip install faster-whisper" if not fw else None,
                blocking=True,
            )
        )

    return checks
