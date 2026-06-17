from __future__ import annotations

import re

from fastapi import HTTPException


class RenameService:
    _INVALID_TITLE_PATTERN = re.compile(r'[<>:"/\\|?*\x00-\x1f]')

    def __init__(self, *, max_title_length: int = 120) -> None:
        self._max_title_length = max_title_length

    def sanitize_title(self, raw_title: str) -> str:
        normalized = " ".join(str(raw_title).split()).strip()
        if not normalized:
            raise HTTPException(status_code=400, detail="title must not be empty.")
        if len(normalized) > self._max_title_length:
            raise HTTPException(status_code=400, detail=f"title must be {self._max_title_length} characters or fewer.")
        if normalized in {".", ".."}:
            raise HTTPException(status_code=400, detail="title is invalid.")
        if self._INVALID_TITLE_PATTERN.search(normalized):
            raise HTTPException(status_code=400, detail="title contains invalid characters.")
        return normalized
