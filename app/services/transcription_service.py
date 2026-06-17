from __future__ import annotations

import contextlib
import logging
import os
import shutil
import time
from typing import Any, Dict, Optional

import ffmpeg
from fastapi import BackgroundTasks, HTTPException, UploadFile

from app.core.config import RuntimeConfigService
from app.services.manifest_service import ManifestService
from app.services.stt_provider_manager import STTProviderManager
from app.services.transcription_pipeline import TranscriptionPipelineService
from app.services.webhook_service import WebhookService
from app.utils.file_utils import now_iso
from app.utils.path_utils import safe_file_suffix, safe_join, sanitize_name
from app.utils.validation_utils import validate_audio_upload


class TranscriptionService:
    def __init__(
        self,
        *,
        config_service: RuntimeConfigService,
        manifest_service: ManifestService,
        webhook_service: WebhookService,
        stt_provider_manager: STTProviderManager,
        logger: logging.Logger,
    ) -> None:
        self._config_service = config_service
        self._manifest_service = manifest_service
        self._webhook_service = webhook_service
        self._stt_provider_manager = stt_provider_manager
        self._logger = logger
        self._pipeline_service = TranscriptionPipelineService(
            safe_join=safe_join,
            now_iso=now_iso,
            apply_noise_reduction=self._try_apply_noise_reduction,
            diarize_and_transcribe=self._diarize_and_transcribe,
            json_to_txt=self._json_to_txt,
            json_to_srt=self._json_to_srt,
            logger=logger,
        )

    @property
    def pipeline_service(self) -> TranscriptionPipelineService:
        return self._pipeline_service

    def _diarize_and_transcribe(self, audio_path: str, json_path: str, lang: Optional[str] = None) -> Dict[str, Any]:
        return self._stt_provider_manager.transcribe(audio_path=audio_path, json_path=json_path, lang=lang)

    def _run_stt(self, audio_path: str, json_path: str, lang: Optional[str] = None) -> Dict[str, Any]:
        return self._stt_provider_manager.transcribe(audio_path=audio_path, json_path=json_path, lang=lang)

    @staticmethod
    def _json_to_txt(json_path: str, txt_path: str) -> None:
        from app.tools import json_to_txt

        json_to_txt(json_path, txt_path)

    @staticmethod
    def _json_to_srt(json_path: str, srt_path: str) -> None:
        from app.tools import json_to_srt

        json_to_srt(json_path, srt_path)

    def _try_apply_noise_reduction(self, input_wav: str, output_wav: str) -> bool:
        settings = self._config_service.snapshot()
        try:
            (
                ffmpeg.input(input_wav)
                .output(
                    output_wav,
                    ac=1,
                    ar=16000,
                    af=(
                        f"highpass=f={settings.speech_band_low_hz},"
                        f"lowpass=f={settings.speech_band_high_hz},"
                        f"afftdn=nf={settings.noise_floor_db}"
                    ),
                )
                .run(overwrite_output=True, quiet=True)
            )
            return True
        except Exception:
            self._logger.exception("Noise reduction failed, using original audio")
            return False

    def transcribe_upload(
        self,
        *,
        user_id: str,
        file: UploadFile,
        transcribe_lang: Optional[str],
        webhook_url: Optional[str],
        background_tasks: BackgroundTasks,
    ) -> Dict[str, Any]:
        validate_audio_upload(file.filename, file.content_type)
        safe_stem = self._pipeline_service.build_safe_stem(file.filename)
        folder_name = f"{safe_stem}_{int(time.time())}"
        job_dir = safe_join(self._config_service.snapshot().base_dir, user_id, folder_name)
        os.makedirs(job_dir, exist_ok=True)
        tmp_path = safe_join(job_dir, f"_upload{safe_file_suffix(file.filename)}")
        with open(tmp_path, "wb") as output:
            shutil.copyfileobj(file.file, output)

        prepared = self._pipeline_service.prepare_audio_for_transcription(job_dir, safe_stem, tmp_path)
        transcript_result = self._pipeline_service.run_transcription(
            job_dir=job_dir,
            safe_stem=safe_stem,
            audio_for_transcription=prepared.audio_for_transcription,
            transcribe_lang=transcribe_lang,
            run_stt=self._run_stt,
        )
        elapsed: Dict[str, float] = {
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
        return {"folder_name": folder_name, "file_name": safe_stem, "elapsed": elapsed}

    def retranscribe(
        self,
        *,
        user_id: str,
        folder_name: str,
        file_name: str,
        transcribe_lang: Optional[str],
    ) -> Dict[str, Any]:
        folder_name = sanitize_name(folder_name, "folder_name")
        file_name = sanitize_name(file_name, "file_name")
        job_dir = safe_join(self._config_service.snapshot().base_dir, user_id, folder_name)
        manifest = self._manifest_service.read(job_dir)

        audio_proc = manifest.get("audio_processing", {})
        noise_applied = audio_proc.get("noise_reduction_applied", False)
        denoised_name = manifest.get("files", {}).get("audio_denoised")
        wav_name = manifest.get("files", {}).get("audio", f"{file_name}.wav")

        if noise_applied and denoised_name:
            audio_path = safe_join(job_dir, denoised_name)
            if not os.path.exists(audio_path):
                audio_path = safe_join(job_dir, wav_name)
        else:
            audio_path = safe_join(job_dir, wav_name)
        if not os.path.exists(audio_path):
            raise HTTPException(status_code=404, detail="Audio file not found. Cannot re-transcribe.")

        json_path = safe_join(job_dir, f"{file_name}.json")
        txt_path = safe_join(job_dir, f"{file_name}.txt")
        json_backup = json_path + ".bak"
        txt_backup = txt_path + ".bak"
        if os.path.exists(json_path):
            shutil.copy2(json_path, json_backup)
        if os.path.exists(txt_path):
            shutil.copy2(txt_path, txt_backup)
        try:
            start = time.monotonic()
            self._run_stt(audio_path, json_path, lang=transcribe_lang)
            self._json_to_txt(json_path, txt_path)
            self._json_to_srt(json_path, safe_join(job_dir, f"{file_name}.srt"))
            elapsed_sec = round(time.monotonic() - start, 2)
        except Exception:
            if os.path.exists(json_backup):
                shutil.move(json_backup, json_path)
            if os.path.exists(txt_backup):
                shutil.move(txt_backup, txt_path)
            raise
        finally:
            for backup in (json_backup, txt_backup):
                with contextlib.suppress(FileNotFoundError):
                    os.remove(backup)

        with open(txt_path, "r", encoding="utf-8") as handle:
            transcript_text = handle.read()
        manifest["status"]["transcribe"] = "done"
        manifest["status"]["summarize"] = "pending"
        manifest["status"]["visualize"] = "pending"
        manifest["updated_at"] = now_iso()
        manifest.setdefault("elapsed", {})["retranscribe_seconds"] = elapsed_sec
        self._manifest_service.write(job_dir, manifest)
        return {
            "folder_name": folder_name,
            "file_name": file_name,
            "transcript": transcript_text,
            "elapsed": {"transcribe_seconds": elapsed_sec},
        }

    def save_transcript(
        self,
        *,
        user_id: str,
        folder_name: str,
        file_name: str,
        transcript_data: list[dict[str, Any]],
    ) -> Dict[str, Any]:
        folder_name = sanitize_name(folder_name, "folder_name")
        file_name = sanitize_name(file_name, "file_name")
        job_dir = safe_join(self._config_service.snapshot().base_dir, user_id, folder_name)
        manifest = self._manifest_service.read(job_dir)
        files = manifest.setdefault("files", {})
        raw_json_name = files.get("transcript_json") or f"{file_name}.json"
        raw_txt_name = files.get("transcript_txt") or f"{file_name}.txt"
        json_name = sanitize_name(raw_json_name, "transcript_json")
        txt_name = sanitize_name(raw_txt_name, "transcript_txt")
        json_path = safe_join(job_dir, json_name)
        txt_path = safe_join(job_dir, txt_name)
        with open(json_path, "w", encoding="utf-8") as handle:
            import json

            json.dump(transcript_data, handle, ensure_ascii=False, indent=2)
        self._json_to_txt(json_path, txt_path)
        self._json_to_srt(json_path, safe_join(job_dir, f"{file_name}.srt"))
        files["transcript_json"] = os.path.basename(json_path)
        files["transcript_txt"] = os.path.basename(txt_path)
        files["transcript_srt"] = f"{file_name}.srt"
        manifest.setdefault("status", {})["transcribe"] = "done"
        manifest["status"]["summarize"] = "pending"
        manifest["status"]["visualize"] = "pending"
        manifest["updated_at"] = now_iso()
        self._manifest_service.write(job_dir, manifest)
        return {"folder_name": folder_name, "file_name": file_name, "segment_count": len(transcript_data)}
