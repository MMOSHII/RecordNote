from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import List

# Files/directories that must exist for a valid frontend setup.
CRITICAL_FRONTEND_ENTRIES: List[str] = [
    "package.json",
    "vite.config.js",
    "src",
    "public",
    "index.html",
]


@dataclass
class FrontendValidationResult:
    exists: bool
    complete: bool
    missing: List[str] = field(default_factory=list)
    path: Path = field(default_factory=Path)

    @property
    def needs_recovery(self) -> bool:
        return not self.exists or not self.complete


def validate_frontend(repo_root: Path) -> FrontendValidationResult:
    """Check whether the frontend/ directory exists and contains critical files."""
    frontend_dir = repo_root / "frontend"

    if not frontend_dir.exists() or not frontend_dir.is_dir():
        return FrontendValidationResult(
            exists=False,
            complete=False,
            missing=list(CRITICAL_FRONTEND_ENTRIES),
            path=frontend_dir,
        )

    missing = [name for name in CRITICAL_FRONTEND_ENTRIES if not (frontend_dir / name).exists()]
    return FrontendValidationResult(
        exists=True,
        complete=len(missing) == 0,
        missing=missing,
        path=frontend_dir,
    )
