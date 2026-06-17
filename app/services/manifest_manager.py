from __future__ import annotations

from typing import Any, Dict, Optional

from app.services.manifest_service import ManifestService
from app.utils.file_utils import now_iso


class ManifestManager:
    def __init__(self, manifest_service: ManifestService) -> None:
        self._manifest_service = manifest_service

    def init_for_upload_session(
        self,
        *,
        job_dir: str,
        user_id: str,
        folder_name: str,
        safe_stem: str,
        original_filename: str,
        upload_id: str,
        total_chunks: int,
        file_size: Optional[int],
        transcribe_lang: Optional[str],
    ) -> Dict[str, Any]:
        manifest = {
            "folder_name": folder_name,
            "file_name": safe_stem,
            "user_id": user_id,
            "created_at": now_iso(),
            "updated_at": now_iso(),
            "status": {
                "transcribe": "uploading",
                "summarize": "pending",
                "visualize": "pending",
                "translate": "pending",
            },
            "files": {
                "original_upload": original_filename,
                "audio": None,
                "audio_denoised": None,
                "transcript_txt": None,
                "transcript_json": None,
            },
            "upload_session": {
                "upload_id": upload_id,
                "total_chunks": total_chunks,
                "received_chunks": [],
                "bytes_received": 0,
                "file_size": file_size,
                "transcribe_lang": transcribe_lang,
            },
            "elapsed": {},
        }
        self._manifest_service.write(job_dir, manifest)
        return manifest

    def update_upload_progress(
        self,
        *,
        job_dir: str,
        received_chunks: list[int],
        total_chunks: int,
        bytes_received: int,
    ) -> Dict[str, Any]:
        manifest = self._manifest_service.read(job_dir)
        upload_session = manifest.setdefault("upload_session", {})
        upload_session["received_chunks"] = sorted(received_chunks)
        upload_session["total_chunks"] = total_chunks
        upload_session["bytes_received"] = bytes_received
        if len(received_chunks) >= total_chunks:
            manifest.setdefault("status", {})["transcribe"] = "processing"
        manifest["updated_at"] = now_iso()
        self._manifest_service.write(job_dir, manifest)
        return manifest

    def merge_final_manifest(self, *, job_dir: str, final_manifest: Dict[str, Any]) -> Dict[str, Any]:
        existing = self._manifest_service.read(job_dir)
        if existing.get("upload_session"):
            final_manifest["upload_session"] = existing["upload_session"]
        final_manifest["updated_at"] = now_iso()
        self._manifest_service.write(job_dir, final_manifest)
        return final_manifest

