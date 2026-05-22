from __future__ import annotations

import os
from typing import Any, Dict, Optional

from fastapi import HTTPException

from app.core.config import RuntimeConfigService
from app.services.manifest_service import ManifestService
from app.utils.file_utils import now_iso, summary_to_html
from app.utils.language_utils import detect_job_language
from app.utils.path_utils import safe_join, sanitize_name


class SummaryService:
    def __init__(self, *, config_service: RuntimeConfigService, manifest_service: ManifestService) -> None:
        self._config_service = config_service
        self._manifest_service = manifest_service

    @staticmethod
    def _load_transcript(path: str) -> str:
        from app.utils import load_transcript

        return load_transcript(path)

    @staticmethod
    def _make_provider(name: str, model: Optional[str], api_key: Optional[str]):
        from app.utils import make_provider

        return make_provider(name, model=model, api_key=api_key)

    @staticmethod
    def _summarize_pipeline(llm, transcript: str, language: str):
        from app.utils import summarize_pipeline

        return summarize_pipeline(llm, transcript, language=language)

    @staticmethod
    def _save_results(base: str, file_path: str, chunks, final_summary: str, json_summary) -> None:
        from app.utils import save_results

        save_results(base, file_path, chunks, final_summary, json_summary)

    @staticmethod
    def _detect_dominant_language(json_path: str):
        from app.utils import detect_dominant_language

        return detect_dominant_language(json_path)

    def summarize(
        self,
        *,
        user_id: str,
        folder_name: str,
        file_name: str,
        provider: str,
        model: Optional[str],
        api_key: Optional[str],
    ) -> Dict[str, Any]:
        folder_name = sanitize_name(folder_name, "folder_name")
        file_name = sanitize_name(file_name, "file_name")
        job_dir = safe_join(self._config_service.snapshot().base_dir, user_id, folder_name)
        manifest = self._manifest_service.read(job_dir)
        out_txt = safe_join(job_dir, f"{file_name}.txt")
        if not os.path.exists(out_txt):
            raise HTTPException(status_code=404, detail="Transcript not found. Run transcription first.")
        llm = self._make_provider(provider, model=model, api_key=api_key)
        transcript = self._load_transcript(out_txt)
        language = detect_job_language(
            job_dir=job_dir,
            file_name=file_name,
            safe_join=safe_join,
            detect_dominant_language=self._detect_dominant_language,
        )
        chunk_summaries, final_summary, json_summary = self._summarize_pipeline(llm, transcript, language=language)
        self._save_results(file_name, job_dir, chunk_summaries, final_summary, json_summary)
        summary_txt_name = f"{file_name}_final_summary.txt"
        summary_html_name = f"{file_name}_final_summary.html"
        with open(safe_join(job_dir, summary_txt_name), "w", encoding="utf-8") as handle:
            handle.write(final_summary)
        with open(safe_join(job_dir, summary_html_name), "w", encoding="utf-8") as handle:
            handle.write(summary_to_html(f"{file_name} - Final Summary", final_summary))
        manifest["provider"] = provider
        manifest["model"] = model
        manifest["status"]["summarize"] = "done"
        manifest["files"]["summary_txt"] = summary_txt_name
        manifest["files"]["summary_html"] = summary_html_name
        manifest["updated_at"] = now_iso()
        self._manifest_service.write(job_dir, manifest)
        return {"file_name": file_name, "summary": final_summary}
