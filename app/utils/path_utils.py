from __future__ import annotations

import os
from typing import Optional

from fastapi import HTTPException


def safe_join(base: str, *paths: str) -> str:
    base_abs = os.path.abspath(base)
    final = os.path.abspath(os.path.join(base_abs, *paths))
    if final == base_abs:
        return final
    if not final.startswith(base_abs + os.sep):
        raise HTTPException(status_code=400, detail="Invalid path.")
    return final


def sanitize_name(value: str, label: str = "name") -> str:
    if "\0" in value:
        raise HTTPException(status_code=400, detail=f"Invalid {label}.")
    clean = os.path.basename(value.strip())
    if not clean:
        raise HTTPException(status_code=400, detail=f"Invalid {label}.")
    return clean


def safe_file_suffix(raw_filename: Optional[str]) -> str:
    suffix = os.path.splitext(raw_filename or "")[1]
    safe = "".join(c for c in suffix.lstrip(".") if c.isalnum())[:8]
    return f".{safe}" if safe else ".audio"


def normalized_file_extension(raw_filename: Optional[str]) -> str:
    return safe_file_suffix(raw_filename).lstrip(".").lower()
