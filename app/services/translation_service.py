from __future__ import annotations

import os
from typing import Any, Dict, Optional

from fastapi import HTTPException

from app.core.config import RuntimeConfigService
from app.services.manifest_service import ManifestService
from app.utils.file_utils import now_iso
from app.utils.language_utils import language_token
from app.utils.path_utils import safe_join, sanitize_name


class TranslationService:
    def __init__(self, *, config_service: RuntimeConfigService, manifest_service: ManifestService) -> None:
        self._config_service = config_service
        self._manifest_service = manifest_service

    @staticmethod
    def _resolve_flores200(value: str) -> str:
        from app.utils.translate import resolve_flores200

        return resolve_flores200(value)

    @staticmethod
    def _get_translator(ct2_model: Optional[str]):
        from app.utils import get_translator

        return get_translator(ct2_model)

    @staticmethod
    def _translate_json(src_json: str, dst_json: str, translator, source_language: str, target_language: str) -> None:
        from app.utils import translate_json_transcript

        translate_json_transcript(src_json, dst_json, translator, source_language, target_language)

    @staticmethod
    def _translate_txt(src_txt: str, dst_txt: str, translator, source_language: str, target_language: str) -> None:
        from app.utils import translate_plain_text_file

        translate_plain_text_file(src_txt, dst_txt, translator, source_language, target_language)

    def translate_outputs(
        self,
        *,
        user_id: str,
        folder_name: str,
        file_name: str,
        source_language: str,
        target_language: str,
        ct2_model: Optional[str],
        selected_files: Optional[list[str]],
    ) -> Dict[str, Any]:
        folder_name = sanitize_name(folder_name, "folder_name")
        file_name = sanitize_name(file_name, "file_name")
        source_language = source_language.strip()
        target_language = target_language.strip()
        if not source_language or not target_language:
            raise HTTPException(status_code=400, detail="source_language and target_language are required.")
        try:
            src_flores = self._resolve_flores200(source_language)
            tgt_flores = self._resolve_flores200(target_language)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        if src_flores == tgt_flores:
            raise HTTPException(
                status_code=400,
                detail=f"Source and target languages cannot be the same (both resolved to '{src_flores}').",
            )
        source_token = language_token(source_language)
        target_token = language_token(target_language)
        lang_pair = f"{source_token}_to_{target_token}"
        job_dir = safe_join(self._config_service.snapshot().base_dir, user_id, folder_name)
        manifest = self._manifest_service.read(job_dir)
        translator = self._get_translator(ct2_model)
        selected = selected_files or ["json", "txt", "summary_txt"]
        translated_files: Dict[str, str] = {}

        if "json" in selected:
            src_json = safe_join(job_dir, f"{file_name}.json")
            if not os.path.exists(src_json):
                raise HTTPException(status_code=404, detail="JSON transcript not found.")
            dst_json_name = f"{file_name}_{lang_pair}.json"
            dst_json = safe_join(job_dir, dst_json_name)
            self._translate_json(src_json, dst_json, translator, source_language, target_language)
            translated_files["transcript_json"] = dst_json_name
        if "txt" in selected:
            src_txt = safe_join(job_dir, f"{file_name}.txt")
            if not os.path.exists(src_txt):
                raise HTTPException(status_code=404, detail="TXT transcript not found.")
            dst_txt_name = f"{file_name}_{lang_pair}.txt"
            dst_txt = safe_join(job_dir, dst_txt_name)
            self._translate_txt(src_txt, dst_txt, translator, source_language, target_language)
            translated_files["transcript_txt"] = dst_txt_name
        if "summary_txt" in selected:
            src_summary = safe_join(job_dir, f"{file_name}_final_summary.txt")
            if not os.path.exists(src_summary):
                raise HTTPException(status_code=404, detail="Final summary TXT not found.")
            dst_summary_name = f"{file_name}_final_summary_{lang_pair}.txt"
            dst_summary = safe_join(job_dir, dst_summary_name)
            self._translate_txt(src_summary, dst_summary, translator, source_language, target_language)
            translated_files["summary_txt"] = dst_summary_name

        if "translations" not in manifest:
            manifest["translations"] = {}
        manifest["translations"][lang_pair] = translated_files
        manifest["status"]["translate"] = "done"
        manifest["updated_at"] = now_iso()
        self._manifest_service.write(job_dir, manifest)
        return {
            "folder_name": folder_name,
            "file_name": file_name,
            "source_language": source_language,
            "target_language": target_language,
            "files": translated_files,
        }
