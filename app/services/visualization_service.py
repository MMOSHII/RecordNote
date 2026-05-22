from __future__ import annotations

import os
from typing import Any, Dict

from fastapi import HTTPException

from app.core.config import RuntimeConfigService
from app.services.manifest_service import ManifestService
from app.utils.file_utils import now_iso
from app.utils.path_utils import safe_join, sanitize_name


class VisualizationService:
    def __init__(self, *, config_service: RuntimeConfigService, manifest_service: ManifestService) -> None:
        self._config_service = config_service
        self._manifest_service = manifest_service

    @staticmethod
    def _load_transcript_visualize(json_path: str):
        from app.tools import load_transcript_vizualize

        return load_transcript_vizualize(json_path)

    @staticmethod
    def _extract_records(data):
        from app.tools import extract_records

        return extract_records(data)

    @staticmethod
    def _generate_timeline(extracted, out_img: str) -> None:
        from app.tools import generate_timeline

        generate_timeline(extracted, out_img)

    def visualize(self, *, user_id: str, folder_name: str, file_name: str) -> Dict[str, Any]:
        folder_name = sanitize_name(folder_name, "folder_name")
        file_name = sanitize_name(file_name, "file_name")
        job_dir = safe_join(self._config_service.snapshot().base_dir, user_id, folder_name)
        manifest = self._manifest_service.read(job_dir)
        out_json = safe_join(job_dir, f"{file_name}.json")
        if not os.path.exists(out_json):
            raise HTTPException(status_code=404, detail="JSON transcript not found.")
        out_img_name = f"{file_name}.png"
        out_img = safe_join(job_dir, out_img_name)
        data = self._load_transcript_visualize(out_json)
        extracted = self._extract_records(data)
        self._generate_timeline(extracted, out_img)
        manifest["status"]["visualize"] = "done"
        manifest["files"]["timeline_png"] = out_img_name
        manifest["updated_at"] = now_iso()
        self._manifest_service.write(job_dir, manifest)
        return {"file_name": file_name, "timeline_image": out_img}
