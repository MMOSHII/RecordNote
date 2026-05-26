from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from app.startup.diagnostics import StartupLogger
from app.startup.frontend_validator import FrontendValidationResult, validate_frontend

# Trusted source repository.  Only this URL is accepted to prevent arbitrary
# repository injection via environment variables or user-supplied input.
_FRONTEND_REPO_URL = "https://github.com/Hadi-Univ/RecordNote"

# Name of the sub-directory inside the repository that contains the frontend.
_FRONTEND_SUBDIR = "frontend"


def _is_trusted_url(url: str) -> bool:
    """Accept only the single hard-coded trusted URL."""
    return url == _FRONTEND_REPO_URL


class FrontendRecovery:
    """Clone the frontend source from the trusted repository and restore it safely."""

    def __init__(self, repo_root: Path, logger: StartupLogger) -> None:
        self.repo_root = repo_root
        self.logger = logger

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def recover(self, *, validation: FrontendValidationResult) -> bool:
        """Attempt to recover the frontend directory.

        Returns True when the frontend is (or becomes) valid, False on failure.
        Guards against infinite loops: if the directory is already healthy,
        the method returns immediately without cloning.
        """
        if not validation.needs_recovery:
            # Nothing to do.
            return True

        frontend_dir = self.repo_root / _FRONTEND_SUBDIR

        self.logger.step(
            "Frontend folder missing or incomplete, restoring automatically...",
            missing=validation.missing,
        )

        if not _is_trusted_url(_FRONTEND_REPO_URL):
            self.logger.error("Frontend recovery failed: repository URL is not trusted.")
            return False

        if not shutil.which("git"):
            self.logger.error("Frontend recovery failed: Git not installed.")
            return False

        backup_path = self._backup_if_partial(validation, frontend_dir)

        try:
            success = self._clone_frontend(frontend_dir)
        except Exception as exc:
            self.logger.error("Frontend recovery failed", error=str(exc))
            self._restore_backup(backup_path, frontend_dir)
            return False

        if not success:
            self._restore_backup(backup_path, frontend_dir)
            return False

        post = validate_frontend(self.repo_root)
        if post.needs_recovery:
            self.logger.error(
                "Frontend recovery completed but structure is still invalid",
                missing=post.missing,
            )
            return False

        if backup_path and backup_path.exists():
            shutil.rmtree(backup_path)
            self.logger.info("Removed frontend backup after successful recovery")

        self.logger.success("Frontend recovery completed successfully.")
        return True

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _backup_if_partial(
        self, validation: FrontendValidationResult, frontend_dir: Path
    ) -> Path | None:
        """Move a partial frontend aside so it can be restored if the clone fails."""
        if not (validation.exists and not validation.complete):
            return None

        backup_path = self.repo_root / "frontend.bak"
        self.logger.warning(
            "Partial frontend detected, backing up before restore",
            backup=str(backup_path),
        )
        if backup_path.exists():
            shutil.rmtree(backup_path)
        shutil.move(str(frontend_dir), str(backup_path))
        return backup_path

    def _restore_backup(self, backup_path: Path | None, frontend_dir: Path) -> None:
        if backup_path and backup_path.exists() and not frontend_dir.exists():
            shutil.move(str(backup_path), str(frontend_dir))
            self.logger.warning("Restored backup after failed recovery")

    def _clone_frontend(self, frontend_dir: Path) -> bool:
        """Sparse-clone the repository and copy only the frontend/ sub-directory."""
        with tempfile.TemporaryDirectory() as tmpdir:
            clone_target = Path(tmpdir) / "repo"

            self.logger.step("Cloning frontend source", url=_FRONTEND_REPO_URL)

            result = subprocess.run(
                [
                    "git",
                    "clone",
                    "--depth",
                    "1",
                    "--filter=blob:none",
                    "--sparse",
                    _FRONTEND_REPO_URL,
                    str(clone_target),
                ],
                capture_output=True,
                text=True,
            )
            if result.returncode != 0:
                self.logger.error(
                    "Git clone failed",
                    stderr=result.stderr.strip(),
                    stdout=result.stdout.strip(),
                )
                return False

            result2 = subprocess.run(
                ["git", "sparse-checkout", "set", _FRONTEND_SUBDIR],
                capture_output=True,
                text=True,
                cwd=str(clone_target),
            )
            if result2.returncode != 0:
                self.logger.error(
                    "Git sparse-checkout failed",
                    stderr=result2.stderr.strip(),
                )
                return False

            cloned_frontend = clone_target / _FRONTEND_SUBDIR
            if not cloned_frontend.exists():
                self.logger.error(
                    "Cloned repository does not contain a frontend/ directory"
                )
                return False

            self.logger.info("Clone successful, moving frontend/ into place")
            shutil.copytree(str(cloned_frontend), str(frontend_dir))
            return True
