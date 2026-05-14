from __future__ import annotations

import json
import os
from typing import Any, Dict

from fastapi import HTTPException


class ManifestService:
    def path(self, job_dir: str) -> str:
        return os.path.join(job_dir, "manifest.json")

    def read(self, job_dir: str) -> Dict[str, Any]:
        path = self.path(job_dir)
        if not os.path.exists(path):
            raise HTTPException(status_code=404, detail="Manifest not found.")
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)

    def write(self, job_dir: str, manifest: Dict[str, Any]) -> None:
        with open(self.path(job_dir), "w", encoding="utf-8") as handle:
            json.dump(manifest, handle, ensure_ascii=False, indent=2)
