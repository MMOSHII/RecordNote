from __future__ import annotations

import json
import os
import shutil
import time
import uuid
from typing import Any, Dict

from fastapi import HTTPException
from filelock import FileLock, Timeout

from app.core.config import RuntimeConfigService
from app.core.constants import MAX_UPLOAD_CHUNKS, UPLOADS_SUBDIR
from app.services.manifest_service import ManifestService
from app.services.transcription_pipeline import TranscriptionPipelineService
from app.services.webhook_service import WebhookService
from app.utils.file_utils import now_iso
from app.utils.path_utils import safe_file_suffix, safe_join, sanitize_name
from app.utils.validation_utils import validate_audio_upload


class UploadService:
    def __init__(
        self,
        config_service: RuntimeConfigService,
        *,
        pipeline_service: TranscriptionPipelineService | None = None,
        manifest_service: ManifestService | None = None,
        webhook_service: WebhookService | None = None,
    ):
        self._config_service = config_service
        self._pipeline_service = pipeline_service
        self._manifest_service = manifest_service
        self._webhook_service = webhook_service

    def upload_dir(self, user_id: str, upload_id: str) -> str:
        safe_uid = sanitize_name(upload_id, "upload_id")
        return safe_join(self._config_service.snapshot().base_dir, user_id, UPLOADS_SUBDIR, safe_uid)

    def read_upload_state(self, upload_directory: str) -> Dict[str, Any]:
        path = os.path.join(upload_directory, "upload_state.json")
        lock_path = os.path.join(upload_directory, "upload_state.lock")
        if not os.path.exists(path):
            raise HTTPException(status_code=404, detail="Upload session not found.")
        try:
            with FileLock(lock_path, timeout=10):
                with open(path, "r", encoding="utf-8") as handle:
                    return json.load(handle)
        except json.JSONDecodeError:
            raise HTTPException(status_code=500, detail="Upload state corrupted.")
        except Timeout:
            raise HTTPException(status_code=503, detail="Server busy handling upload chunks. Try again.")

    def write_upload_state(self, upload_directory: str, state: Dict[str, Any]) -> None:
        path = os.path.join(upload_directory, "upload_state.json")
        lock_path = os.path.join(upload_directory, "upload_state.lock")
        try:
            with FileLock(lock_path, timeout=10):
                with open(path, "w", encoding="utf-8") as handle:
                    json.dump(state, handle, ensure_ascii=False, indent=2)
        except Timeout:
            raise HTTPException(status_code=503, detail="Server busy handling upload chunks. Try again.")

    def init_session(
        self,
        *,
        user_id: str,
        filename: str,
        total_chunks: int,
        file_size: int | None,
        transcribe_lang: str | None,
    ) -> Dict[str, Any]:
        validate_audio_upload(filename)
        if total_chunks < 1 or total_chunks > MAX_UPLOAD_CHUNKS:
            raise HTTPException(status_code=400, detail=f"total_chunks must be between 1 and {MAX_UPLOAD_CHUNKS}.")
        orig_filename = filename or "recording"
        orig_suffix = safe_file_suffix(orig_filename)
        safe_stem = TranscriptionPipelineService.build_safe_stem(orig_filename)
        upload_id = f"up_{uuid.uuid4().hex}"
        upload_directory = self.upload_dir(user_id, upload_id)
        os.makedirs(upload_directory, exist_ok=True)
        state: Dict[str, Any] = {
            "upload_id": upload_id,
            "user_id": user_id,
            "original_filename": orig_filename,
            "safe_stem": safe_stem,
            "orig_suffix": orig_suffix,
            "total_chunks": total_chunks,
            "file_size": file_size,
            "transcribe_lang": transcribe_lang,
            "received_chunks": [],
            "created_at": now_iso(),
        }
        self.write_upload_state(upload_directory, state)
        return {"upload_id": upload_id, "total_chunks": total_chunks, "received_chunks": []}

    def save_chunk(self, *, user_id: str, upload_id: str, chunk_index: int, chunk_file) -> Dict[str, Any]:
        upload_directory = self.upload_dir(user_id, upload_id)
        chunk_filename = f"chunk_{chunk_index:06d}.bin"
        chunk_path = safe_join(upload_directory, chunk_filename)
        with open(chunk_path, "wb") as output:
            shutil.copyfileobj(chunk_file, output)

        state_path = os.path.join(upload_directory, "upload_state.json")
        lock_path = os.path.join(upload_directory, "upload_state.lock")
        try:
            with FileLock(lock_path, timeout=15):
                with open(state_path, "r", encoding="utf-8") as handle:
                    state = json.load(handle)
                if state.get("user_id") != user_id:
                    raise HTTPException(status_code=403, detail="Access denied.")
                total_chunks: int = state["total_chunks"]
                if chunk_index < 0 or chunk_index >= total_chunks:
                    raise HTTPException(
                        status_code=400,
                        detail=f"chunk_index must be between 0 and {total_chunks - 1}.",
                    )
                received = state.get("received_chunks", [])
                if chunk_index not in received:
                    received.append(chunk_index)
                    received.sort()
                    state["received_chunks"] = received
                    with open(state_path, "w", encoding="utf-8") as handle:
                        json.dump(state, handle, ensure_ascii=False, indent=2)
        except Timeout:
            raise HTTPException(status_code=503, detail=f"Server busy tracking chunk {chunk_index}. Please retry.")

        all_received = len(received) == total_chunks
        return {
            "upload_id": upload_id,
            "chunk_index": chunk_index,
            "total_chunks": total_chunks,
            "received_chunks": received,
            "complete": all_received,
        }

    def get_status(self, *, user_id: str, upload_id: str) -> Dict[str, Any]:
        upload_directory = self.upload_dir(user_id, upload_id)
        state = self.read_upload_state(upload_directory)
        if state.get("user_id") != user_id:
            raise HTTPException(status_code=403, detail="Access denied.")
        total_chunks: int = state["total_chunks"]
        received = state["received_chunks"]
        received_set = set(received)
        missing = [i for i in range(total_chunks) if i not in received_set]
        return {
            "upload_id": upload_id,
            "total_chunks": total_chunks,
            "received_chunks": received,
            "missing_chunks": missing,
            "complete": len(missing) == 0,
        }

    def complete(
        self,
        *,
        user_id: str,
        upload_id: str,
        transcribe_lang: str | None,
        webhook_url: str | None,
        background_tasks,
    ) -> Dict[str, Any]:
        if not self._pipeline_service or not self._manifest_service or not self._webhook_service:
            raise RuntimeError("UploadService is missing required pipeline dependencies.")
        upload_directory = self.upload_dir(user_id, upload_id)
        state = self.read_upload_state(upload_directory)
        if state.get("user_id") != user_id:
            raise HTTPException(status_code=403, detail="Access denied.")

        total_chunks: int = state["total_chunks"]
        received = state["received_chunks"]
        if len(received) != total_chunks:
            received_set = set(received)
            missing = [i for i in range(total_chunks) if i not in received_set]
            raise HTTPException(status_code=400, detail=f"Upload incomplete. Missing chunks: {missing}")

        safe_stem: str = state["safe_stem"]
        orig_suffix: str = state["orig_suffix"]
        transcribe_lang = transcribe_lang or state.get("transcribe_lang")

        folder_name = f"{safe_stem}_{int(time.time())}"
        job_dir = safe_join(self._config_service.snapshot().base_dir, user_id, folder_name)
        os.makedirs(job_dir, exist_ok=True)
        start = time.monotonic()
        tmp_path = safe_join(job_dir, f"_upload{orig_suffix}")
        with open(tmp_path, "wb") as out_file:
            for idx in range(total_chunks):
                chunk_path = safe_join(upload_directory, f"chunk_{idx:06d}.bin")
                if not os.path.exists(chunk_path):
                    raise HTTPException(status_code=400, detail=f"Chunk file missing for index {idx}.")
                with open(chunk_path, "rb") as in_file:
                    shutil.copyfileobj(in_file, out_file)

        shutil.rmtree(upload_directory, ignore_errors=True)
        assemble_seconds = round(time.monotonic() - start, 2)

        prepared = self._pipeline_service.prepare_audio_for_transcription(job_dir, safe_stem, tmp_path)
        transcript_result = self._pipeline_service.run_transcription(
            job_dir=job_dir,
            safe_stem=safe_stem,
            audio_for_transcription=prepared.audio_for_transcription,
            transcribe_lang=transcribe_lang,
        )
        elapsed: Dict[str, float] = {
            "assemble_seconds": assemble_seconds,
            "convert_seconds": prepared.convert_seconds,
            "transcribe_seconds": transcript_result["transcribe_seconds"],
        }
        manifest = self._pipeline_service.build_manifest_payload(
            user_id=user_id,
            folder_name=folder_name,
            safe_stem=safe_stem,
            prepared=prepared,
            transcript_paths=transcript_result,
            elapsed=elapsed,
        )
        self._manifest_service.write(job_dir, manifest)
        if webhook_url:
            background_tasks.add_task(
                self._webhook_service.fire,
                webhook_url,
                {
                    "event": "transcribe_complete",
                    "folder_name": folder_name,
                    "file_name": safe_stem,
                    "elapsed": elapsed,
                    "manifest": manifest,
                },
            )
        return {"message": "Transcription complete", "folder_name": folder_name, "file_name": safe_stem, "elapsed": elapsed}
