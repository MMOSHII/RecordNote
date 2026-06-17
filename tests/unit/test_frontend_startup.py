from __future__ import annotations

import shutil
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from app.startup.dependency_installer import install_frontend_dependencies, _detect_package_manager
from app.startup.diagnostics import StartupLogger
from app.startup.frontend_recovery import FrontendRecovery
from app.startup.frontend_validator import (
    CRITICAL_FRONTEND_ENTRIES,
    FrontendValidationResult,
    validate_frontend,
)


# ---------------------------------------------------------------------------
# frontend_validator
# ---------------------------------------------------------------------------


def test_validate_frontend_missing_dir(tmp_path: Path):
    result = validate_frontend(tmp_path)
    assert result.exists is False
    assert result.complete is False
    assert result.needs_recovery is True
    assert set(result.missing) == set(CRITICAL_FRONTEND_ENTRIES)


def test_validate_frontend_complete(tmp_path: Path):
    frontend = tmp_path / "frontend"
    frontend.mkdir()
    for name in CRITICAL_FRONTEND_ENTRIES:
        entry = frontend / name
        if name in {"src", "public"}:
            entry.mkdir()
        else:
            entry.write_text("", encoding="utf-8")

    result = validate_frontend(tmp_path)
    assert result.exists is True
    assert result.complete is True
    assert result.needs_recovery is False
    assert result.missing == []


def test_validate_frontend_partial(tmp_path: Path):
    frontend = tmp_path / "frontend"
    frontend.mkdir()
    # Only write package.json — the rest are missing.
    (frontend / "package.json").write_text("{}", encoding="utf-8")

    result = validate_frontend(tmp_path)
    assert result.exists is True
    assert result.complete is False
    assert result.needs_recovery is True
    assert "package.json" not in result.missing
    assert "vite.config.js" in result.missing


def test_validate_frontend_dir_is_file(tmp_path: Path):
    # Edge case: frontend exists but is a file, not a directory.
    (tmp_path / "frontend").write_text("not a dir", encoding="utf-8")
    result = validate_frontend(tmp_path)
    assert result.exists is False
    assert result.needs_recovery is True


# ---------------------------------------------------------------------------
# frontend_recovery – unit tests that mock subprocess/git
# ---------------------------------------------------------------------------


class _FakeLogger(StartupLogger):
    """Capture log calls for assertion."""

    def __init__(self):
        super().__init__()
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.successes: list[str] = []

    def error(self, message: str, **data):  # type: ignore[override]
        self.errors.append(message)

    def warning(self, message: str, **data):  # type: ignore[override]
        self.warnings.append(message)

    def success(self, message: str, **data):  # type: ignore[override]
        self.successes.append(message)

    def step(self, message: str, **data):
        pass

    def info(self, message: str, **data):
        pass


def _valid_validation(repo_root: Path) -> FrontendValidationResult:
    """Return a result that says the frontend is already healthy."""
    return FrontendValidationResult(
        exists=True, complete=True, missing=[], path=repo_root / "frontend"
    )


def _missing_validation(repo_root: Path) -> FrontendValidationResult:
    """Return a result that says the frontend directory is absent."""
    return FrontendValidationResult(
        exists=False,
        complete=False,
        missing=list(CRITICAL_FRONTEND_ENTRIES),
        path=repo_root / "frontend",
    )


def test_recover_skips_when_frontend_healthy(tmp_path: Path):
    logger = _FakeLogger()
    recovery = FrontendRecovery(repo_root=tmp_path, logger=logger)
    validation = _valid_validation(tmp_path)
    assert recovery.recover(validation=validation) is True
    assert not logger.errors


def test_recover_fails_when_git_not_found(tmp_path: Path):
    logger = _FakeLogger()
    recovery = FrontendRecovery(repo_root=tmp_path, logger=logger)
    validation = _missing_validation(tmp_path)

    with patch("shutil.which", return_value=None):
        result = recovery.recover(validation=validation)

    assert result is False
    assert any("Git not installed" in e for e in logger.errors)


def test_recover_fails_when_clone_fails(tmp_path: Path):
    logger = _FakeLogger()
    recovery = FrontendRecovery(repo_root=tmp_path, logger=logger)
    validation = _missing_validation(tmp_path)

    fake_run = MagicMock()
    fake_run.return_value = MagicMock(returncode=1, stderr="network error", stdout="")

    with patch("shutil.which", return_value="/usr/bin/git"), \
         patch("subprocess.run", fake_run):
        result = recovery.recover(validation=validation)

    assert result is False
    assert any("Git clone failed" in e for e in logger.errors)


def test_recover_restores_backup_after_failed_clone(tmp_path: Path):
    """A partial frontend is backed up; if the clone fails, the backup is restored."""
    frontend_dir = tmp_path / "frontend"
    frontend_dir.mkdir()
    (frontend_dir / "package.json").write_text("{}", encoding="utf-8")

    logger = _FakeLogger()
    recovery = FrontendRecovery(repo_root=tmp_path, logger=logger)

    # Partial validation: exists but not complete.
    partial_validation = FrontendValidationResult(
        exists=True,
        complete=False,
        missing=["vite.config.js", "src", "public", "index.html"],
        path=frontend_dir,
    )

    fake_run = MagicMock(return_value=MagicMock(returncode=1, stderr="err", stdout=""))

    with patch("shutil.which", return_value="/usr/bin/git"), \
         patch("subprocess.run", fake_run):
        result = recovery.recover(validation=partial_validation)

    assert result is False
    # Backup should have been restored.
    assert frontend_dir.exists()
    assert (frontend_dir / "package.json").exists()
    assert any("Restored backup" in w for w in logger.warnings)


def test_recover_succeeds_with_mocked_clone(tmp_path: Path):
    """Happy-path: git succeeds and the frontend/ appears in the temp clone."""
    logger = _FakeLogger()
    recovery = FrontendRecovery(repo_root=tmp_path, logger=logger)
    validation = _missing_validation(tmp_path)

    def fake_run_side_effect(cmd, **kwargs):
        # On the first call (git clone ...), create the expected directory structure
        # inside the clone target so that the recovery code can find it.
        if "clone" in cmd:
            clone_target = Path(cmd[-1])
            fe = clone_target / "frontend"
            fe.mkdir(parents=True, exist_ok=True)
            for name in CRITICAL_FRONTEND_ENTRIES:
                entry = fe / name
                if name in {"src", "public"}:
                    entry.mkdir(exist_ok=True)
                else:
                    entry.write_text("", encoding="utf-8")
        return MagicMock(returncode=0, stderr="", stdout="")

    with patch("shutil.which", return_value="/usr/bin/git"), \
         patch("subprocess.run", side_effect=fake_run_side_effect):
        result = recovery.recover(validation=validation)

    assert result is True
    assert any("recovery completed successfully" in s for s in logger.successes)
    assert (tmp_path / "frontend" / "package.json").exists()


# ---------------------------------------------------------------------------
# dependency_installer
# ---------------------------------------------------------------------------


def test_install_skips_when_node_modules_exists(tmp_path: Path):
    frontend = tmp_path / "frontend"
    frontend.mkdir()
    (frontend / "node_modules").mkdir()

    logger = _FakeLogger()
    result = install_frontend_dependencies(repo_root=tmp_path, logger=logger)
    assert result is True


def test_install_fails_when_no_frontend_dir(tmp_path: Path):
    logger = _FakeLogger()
    result = install_frontend_dependencies(repo_root=tmp_path, logger=logger)
    assert result is False
    assert any("not found" in w for w in logger.warnings)


def test_install_fails_when_no_package_manager(tmp_path: Path):
    frontend = tmp_path / "frontend"
    frontend.mkdir()
    (frontend / "package.json").write_text("{}", encoding="utf-8")

    logger = _FakeLogger()
    with patch("shutil.which", return_value=None):
        result = install_frontend_dependencies(repo_root=tmp_path, logger=logger)
    assert result is False
    assert any("no package manager" in e for e in logger.errors)


def test_detect_package_manager_prefers_pnpm(tmp_path: Path):
    frontend = tmp_path / "frontend"
    frontend.mkdir()
    (frontend / "pnpm-lock.yaml").write_text("", encoding="utf-8")

    with patch("shutil.which", side_effect=lambda x: f"/usr/bin/{x}" if x == "pnpm" else None):
        pm = _detect_package_manager(frontend)
    assert pm == "pnpm"


def test_detect_package_manager_falls_back_to_npm(tmp_path: Path):
    frontend = tmp_path / "frontend"
    frontend.mkdir()

    with patch("shutil.which", side_effect=lambda x: "/usr/bin/npm" if x == "npm" else None):
        pm = _detect_package_manager(frontend)
    assert pm == "npm"
