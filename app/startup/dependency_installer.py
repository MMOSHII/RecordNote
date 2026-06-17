from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Optional

from app.startup.diagnostics import StartupLogger


def _detect_package_manager(frontend_dir: Path) -> Optional[str]:
    """Return the preferred package manager based on lockfile presence."""
    if (frontend_dir / "pnpm-lock.yaml").exists() and shutil.which("pnpm"):
        return "pnpm"
    if (frontend_dir / "yarn.lock").exists() and shutil.which("yarn"):
        return "yarn"
    if shutil.which("npm"):
        return "npm"
    return None


def install_frontend_dependencies(
    *,
    repo_root: Path,
    logger: StartupLogger,
    force: bool = False,
) -> bool:
    """Install frontend Node.js dependencies if they are not already present.

    Returns True when dependencies are (or become) installed, False on failure.
    Pass ``force=True`` to re-install even when node_modules already exists.
    """
    frontend_dir = repo_root / "frontend"
    if not frontend_dir.exists():
        logger.warning("Frontend directory not found; skipping dependency install")
        return False

    node_modules = frontend_dir / "node_modules"
    if not force and node_modules.exists():
        logger.info("Frontend dependencies already installed; skipping")
        return True

    pm = _detect_package_manager(frontend_dir)
    if pm is None:
        logger.error(
            "Frontend dependency install failed: no package manager found",
            fix="Install Node.js and npm (https://nodejs.org/)",
        )
        return False

    logger.step(f"Installing frontend dependencies with {pm}", frontend=str(frontend_dir))
    result = subprocess.run(
        [pm, "install"],
        cwd=str(frontend_dir),
    )
    if result.returncode != 0:
        logger.error("Frontend dependency install failed", package_manager=pm)
        return False

    logger.success("Frontend dependencies installed", package_manager=pm)
    return True
