from __future__ import annotations

from typing import Optional

from fastapi import HTTPException

from app.core.constants import ALLOWED_AUDIO_EXTENSIONS, DISALLOWED_VIDEO_EXTENSIONS
from app.utils.path_utils import normalized_file_extension


def validate_audio_upload(filename: Optional[str], content_type: Optional[str] = None) -> None:
    extension = normalized_file_extension(filename)
    normalized_content_type = (content_type or "").strip().lower()
    if extension in DISALLOWED_VIDEO_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Video uploads are not allowed. Please upload an audio file.")
    if normalized_content_type.startswith("video/"):
        raise HTTPException(status_code=400, detail="Video uploads are not allowed. Please upload an audio file.")
    if extension not in ALLOWED_AUDIO_EXTENSIONS and not normalized_content_type.startswith("audio/"):
        raise HTTPException(status_code=400, detail="Unsupported audio format.")
