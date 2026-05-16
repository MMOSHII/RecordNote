from __future__ import annotations

import os
from pathlib import Path
from threading import RLock


class PromptLoaderService:
    def __init__(
        self,
        *,
        prompts_root: str | None = None,
        override_root: str | None = None,
        default_version: str | None = None,
    ) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        self._prompts_root = Path(prompts_root or repo_root / "app" / "prompts")
        self._override_root = Path(override_root) if override_root else None
        self._default_version = default_version or os.getenv("PROMPT_DEFAULT_VERSION", "")
        self._cache: dict[str, tuple[float, str]] = {}
        self._lock = RLock()

    def _read_with_cache(self, path: Path) -> str:
        key = str(path)
        mtime = path.stat().st_mtime
        with self._lock:
            cached = self._cache.get(key)
            if cached and cached[0] == mtime:
                return cached[1]
            content = path.read_text(encoding="utf-8")
            self._cache[key] = (mtime, content)
            return content

    def _candidates(self, domain: str, template_name: str, version: str | None) -> list[Path]:
        selected_version = (version or self._default_version or "").strip()
        override_root_env = os.getenv("PROMPT_OVERRIDE_DIR", "").strip()
        override_root = Path(override_root_env) if override_root_env else self._override_root

        roots: list[Path] = []
        if override_root:
            roots.append(override_root)
        roots.append(self._prompts_root)

        file_name = template_name if template_name.endswith(".txt") else f"{template_name}.txt"
        candidates: list[Path] = []
        for root in roots:
            if selected_version:
                candidates.append(root / domain / selected_version / file_name)
            candidates.append(root / domain / file_name)
        return candidates

    def load(self, *, domain: str, template_name: str, version: str | None = None) -> str:
        for candidate in self._candidates(domain=domain, template_name=template_name, version=version):
            if candidate.exists() and candidate.is_file():
                return self._read_with_cache(candidate)
        raise FileNotFoundError(
            f"Prompt template '{template_name}' for domain '{domain}' was not found in prompt roots"
        )

    def clear_cache(self) -> None:
        with self._lock:
            self._cache.clear()
