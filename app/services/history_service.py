from __future__ import annotations

import os
import re
import shutil
import threading
from typing import Any, Dict, Optional

from fastapi import HTTPException

from app.core.config import RuntimeConfigService
from app.core.constants import FILE_KEY_MAP
from app.repositories.history_repository import HistoryRepository
from app.services.manifest_service import ManifestService
from app.services.rename_service import RenameService
from app.utils.file_utils import now_iso
from app.utils.language_utils import detect_job_language
from app.utils.path_utils import safe_join, sanitize_name


class HistoryService:
    _rename_locks: Dict[str, threading.Lock] = {}
    _rename_locks_guard = threading.Lock()

    def __init__(
        self,
        *,
        config_service: RuntimeConfigService,
        manifest_service: ManifestService,
        history_repository: Optional[HistoryRepository] = None,
        rename_service: Optional[RenameService] = None,
    ) -> None:
        self._config_service = config_service
        self._manifest_service = manifest_service
        self._history_repository = history_repository or HistoryRepository(
            config_service=config_service,
            manifest_service=manifest_service,
        )
        self._rename_service = rename_service or RenameService()

    @staticmethod
    def _display_title(manifest: Dict[str, Any]) -> str:
        return str(
            manifest.get("title")
            or manifest.get("display_title")
            or manifest.get("file_name")
            or manifest.get("folder_name")
            or "Untitled"
        )

    @classmethod
    def _lock_for_history(cls, *, user_id: str, history_id: str) -> threading.Lock:
        key = f"{sanitize_name(user_id, 'user_id')}::{sanitize_name(history_id, 'history_id')}"
        with cls._rename_locks_guard:
            lock = cls._rename_locks.get(key)
            if lock is None:
                lock = threading.Lock()
                cls._rename_locks[key] = lock
            return lock

    @staticmethod
    def _detect_dominant_language(json_path: str):
        from app.utils import detect_dominant_language

        return detect_dominant_language(json_path)

    @staticmethod
    def _extract_status_string(status: Any) -> str:
        if isinstance(status, str):
            return status
        if isinstance(status, dict):
            return str(status.get("visualize") or status.get("summarize") or status.get("transcribe") or "unknown")
        return "unknown"

    def delete_jobs(self, *, user_id: str, folder_names: list[str]) -> Dict[str, Any]:
        if not folder_names:
            raise HTTPException(status_code=400, detail="folder_names must not be empty.")
        deleted: list[str] = []
        not_found: list[str] = []
        for raw_name in folder_names:
            folder_name = sanitize_name(raw_name, "folder_name")
            job_dir = safe_join(self._config_service.snapshot().base_dir, user_id, folder_name)
            if not os.path.isdir(job_dir):
                not_found.append(folder_name)
                continue
            shutil.rmtree(job_dir)
            deleted.append(folder_name)
        return {"deleted": deleted, "not_found": not_found}

    def list_history(self, *, user_id: str, page: int = 1, page_size: int = 20) -> Dict[str, Any]:
        user_root = safe_join(self._config_service.snapshot().base_dir, user_id)
        if not os.path.exists(user_root):
            return {
                "jobs": [],
                "pagination": {"page": page, "page_size": page_size, "total": 0, "has_next": False},
                "summary": {"total_jobs": 0, "completed_jobs": 0, "pending_jobs": 0, "recent_jobs": []},
            }
        jobs: list[Dict[str, Any]] = []
        for folder in sorted(os.listdir(user_root), reverse=True):
            job_dir = os.path.join(user_root, folder)
            if not os.path.isdir(job_dir):
                continue
            if not os.path.exists(os.path.join(job_dir, "manifest.json")):
                continue
            try:
                manifest = self._manifest_service.read(job_dir)
                manifest["display_title"] = self._display_title(manifest)
                jobs.append(manifest)
            except Exception:
                continue
        total = len(jobs)
        completed_jobs = sum(
            1 for job in jobs if self._extract_status_string(job.get("status")).lower() in {"done", "completed"}
        )
        pending_jobs = sum(1 for job in jobs if self._extract_status_string(job.get("status")).lower() == "pending")
        start = (page - 1) * page_size
        end = start + page_size
        return {
            "jobs": jobs[start:end],
            "pagination": {
                "page": page,
                "page_size": page_size,
                "total": total,
                "has_next": end < total,
            },
            "summary": {
                "total_jobs": total,
                "completed_jobs": completed_jobs,
                "pending_jobs": pending_jobs,
                "recent_jobs": jobs[:5],
            },
        }

    def get_job(self, *, user_id: str, folder_name: str) -> Dict[str, Any]:
        job_dir = safe_join(self._config_service.snapshot().base_dir, user_id, sanitize_name(folder_name, "folder_name"))
        manifest = self._manifest_service.read(job_dir)
        detected_source_language = ""
        file_name = manifest.get("file_name")
        if file_name:
            detected_source_language = detect_job_language(
                job_dir=job_dir,
                file_name=file_name,
                safe_join=safe_join,
                detect_dominant_language=self._detect_dominant_language,
            )
        return {**manifest, "display_title": self._display_title(manifest), "detected_source_language": detected_source_language}

    def rename_history(self, *, user_id: str, history_id: str, title: str) -> Dict[str, Any]:
        clean_title = self._rename_service.sanitize_title(title)
        history_key = sanitize_name(history_id, "history_id")
        with self._lock_for_history(user_id=user_id, history_id=history_key):
            manifest = self._history_repository.read_manifest(user_id=user_id, history_id=history_key)
            if clean_title == self._display_title(manifest):
                return {
                    "history_id": history_key,
                    "title": clean_title,
                    "updated_at": manifest.get("updated_at"),
                }

            manifest.setdefault("metadata", {})
            manifest["metadata"].setdefault("original_folder_name", manifest.get("folder_name"))
            manifest["metadata"].setdefault("original_file_name", manifest.get("file_name"))
            manifest["title"] = clean_title
            manifest["updated_at"] = now_iso()
            self._history_repository.write_manifest(user_id=user_id, history_id=history_key, manifest=manifest)
            return {
                "history_id": history_key,
                "title": clean_title,
                "updated_at": manifest["updated_at"],
            }

    def resolve_download(
        self,
        *,
        user_id: str,
        folder_name: str,
        file_type: str,
        lang_pair: Optional[str],
    ) -> Dict[str, str]:
        job_dir = safe_join(self._config_service.snapshot().base_dir, user_id, sanitize_name(folder_name, "folder_name"))
        manifest = self._manifest_service.read(job_dir)
        mf_key = FILE_KEY_MAP[file_type]
        if lang_pair:
            if not re.fullmatch(r"[a-z0-9][a-z0-9_]{0,38}_to_[a-z0-9][a-z0-9_]{0,38}", lang_pair):
                raise HTTPException(status_code=400, detail="Invalid lang_pair value.")
            translations = manifest.get("translations", {})
            if lang_pair not in translations:
                raise HTTPException(status_code=404, detail=f"Translation '{lang_pair}' not found.")
            raw_filename = translations[lang_pair].get(mf_key)
            if not raw_filename:
                raise HTTPException(
                    status_code=404,
                    detail=f"'{file_type}' is not available for translation '{lang_pair}'.",
                )
        else:
            raw_filename = manifest.get("files", {}).get(mf_key)
            if not raw_filename:
                raise HTTPException(status_code=404, detail=f"{file_type} is not available yet.")
        filename = sanitize_name(raw_filename, "filename")
        file_path = safe_join(job_dir, filename)
        if not os.path.exists(file_path):
            raise HTTPException(status_code=404, detail="File not found on disk.")
        return {"file_path": file_path, "filename": os.path.basename(file_path)}
