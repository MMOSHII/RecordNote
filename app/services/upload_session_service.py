from __future__ import annotations

import os
import time
import uuid
from typing import Any, Dict

from app.core.config import RuntimeConfigService
from app.core.constants import UPLOADS_SUBDIR
from app.services.transcription_pipeline import TranscriptionPipelineService
from app.utils.file_utils import now_iso
from app.utils.path_utils import safe_file_suffix, safe_join, sanitize_name


class UploadSessionService:
    def __init__(self, config_service: RuntimeConfigService) -> None:
        self._config_service = config_service

    def upload_dir(self, user_id: str, upload_id: str) -> str:
        safe_uid = sanitize_name(upload_id, "upload_id")
        return safe_join(self._config_service.snapshot().base_dir, user_id, UPLOADS_SUBDIR, safe_uid)

    def build_initial_state(
        self,
        *,
        user_id: str,
        filename: str,
        total_chunks: int,
        file_size: int | None,
        transcribe_lang: str | None,
    ) -> Dict[str, Any]:
        orig_filename = filename or "recording"
        orig_suffix = safe_file_suffix(orig_filename)
        safe_stem = TranscriptionPipelineService.build_safe_stem(orig_filename)
        upload_id = f"up_{uuid.uuid4().hex}"
        folder_name = f"{safe_stem}_{int(time.time())}"
        return {
            "upload_id": upload_id,
            "user_id": user_id,
            "original_filename": orig_filename,
            "safe_stem": safe_stem,
            "orig_suffix": orig_suffix,
            "folder_name": folder_name,
            "total_chunks": total_chunks,
            "file_size": file_size,
            "transcribe_lang": transcribe_lang,
            "received_chunks": [],
            "bytes_received": 0,
            "created_at": now_iso(),
            "updated_at": now_iso(),
        }

    def ensure_directories(self, *, user_id: str, upload_id: str, folder_name: str) -> tuple[str, str]:
        upload_directory = self.upload_dir(user_id, upload_id)
        job_dir = safe_join(self._config_service.snapshot().base_dir, user_id, folder_name)
        os.makedirs(upload_directory, exist_ok=True)
        os.makedirs(job_dir, exist_ok=True)
        return upload_directory, job_dir

