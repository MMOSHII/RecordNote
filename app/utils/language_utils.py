from __future__ import annotations

import os
from typing import Callable

from fastapi import HTTPException


def detect_job_language(
    *,
    job_dir: str,
    file_name: str,
    safe_join: Callable[[str, str], str],
    detect_dominant_language: Callable[[str], tuple[str, str]],
) -> str:
    json_path = safe_join(job_dir, f"{file_name}.json")
    if os.path.exists(json_path):
        language, _ = detect_dominant_language(json_path)
        if language:
            return language
    return "Indonesian"


def language_token(value: str) -> str:
    cleaned = "".join(c.lower() if c.isalnum() else "_" for c in value.strip())
    token = "_".join(part for part in cleaned.split("_") if part)
    if not token:
        raise HTTPException(status_code=400, detail="Invalid language value.")
    return token[:40]
