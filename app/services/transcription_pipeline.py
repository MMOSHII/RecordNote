from __future__ import annotations

import os
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional

import ffmpeg


@dataclass(frozen=True)
class PreparedAudio:
    wav_name: str
    wav_path: str
    denoised_wav_name: str
    denoised_wav_path: str
    noise_reduction_applied: bool
    audio_for_transcription: str
    convert_seconds: float


class TranscriptionPipelineService:
    def __init__(
        self,
        *,
        safe_join: Callable[[str, str], str],
        now_iso: Callable[[], str],
        apply_noise_reduction: Callable[[str, str], bool],
        diarize_and_transcribe: Callable[..., None],
        json_to_txt: Callable[[str, str], None],
        json_to_srt: Callable[[str, str], None],
        logger: Any,
    ) -> None:
        self._safe_join = safe_join
        self._now_iso = now_iso
        self._apply_noise_reduction = apply_noise_reduction
        self._diarize_and_transcribe = diarize_and_transcribe
        self._json_to_txt = json_to_txt
        self._json_to_srt = json_to_srt
        self._logger = logger

    @staticmethod
    def build_safe_stem(raw_filename: Optional[str], default: str = "recording") -> str:
        original_stem = os.path.splitext(raw_filename or default)[0]
        safe_stem = "".join(c if c.isalnum() or c in "-_" else "_" for c in original_stem).strip("_")
        return safe_stem or default

    def prepare_audio_for_transcription(self, job_dir: str, safe_stem: str, tmp_path: str) -> PreparedAudio:
        t_convert = time.monotonic()
        wav_name = f"{safe_stem}.wav"
        wav_path = self._safe_join(job_dir, wav_name)
        ffmpeg.input(tmp_path).output(
            wav_path,
            ac=1,
            ar=16000,
            af="loudnorm=I=-16:LRA=11:TP=-1.5",
        ).run(
            overwrite_output=True, quiet=True
        )
        os.remove(tmp_path)

        denoised_wav_name = f"{safe_stem}_denoised.wav"
        denoised_wav_path = self._safe_join(job_dir, denoised_wav_name)
        noise_reduction_applied = self._apply_noise_reduction(wav_path, denoised_wav_path)
        audio_for_transcription = denoised_wav_path if noise_reduction_applied else wav_path
        convert_seconds = round(time.monotonic() - t_convert, 2)

        return PreparedAudio(
            wav_name=wav_name,
            wav_path=wav_path,
            denoised_wav_name=denoised_wav_name,
            denoised_wav_path=denoised_wav_path,
            noise_reduction_applied=noise_reduction_applied,
            audio_for_transcription=audio_for_transcription,
            convert_seconds=convert_seconds,
        )

    def run_transcription(
        self,
        *,
        job_dir: str,
        safe_stem: str,
        audio_for_transcription: str,
        transcribe_lang: Optional[str],
        run_stt: Optional[Callable[[str, str, Optional[str]], Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        json_name = self._safe_join(job_dir, f"{safe_stem}.json")
        txt_name = self._safe_join(job_dir, f"{safe_stem}.txt")
        srt_name = self._safe_join(job_dir, f"{safe_stem}.srt")
        self._logger.info("Starting transcription", extra={"file_name": safe_stem})
        t_transcribe = time.monotonic()
        if run_stt is not None:
            provider_meta = run_stt(audio_for_transcription, json_name, transcribe_lang)
        else:
            legacy_result = self._diarize_and_transcribe(audio_for_transcription, json_name, lang=transcribe_lang)
            provider_meta = legacy_result if isinstance(legacy_result, dict) else {}
        self._json_to_txt(json_name, txt_name)
        self._json_to_srt(json_name, srt_name)
        transcribe_seconds = round(time.monotonic() - t_transcribe, 2)
        return {
            "json_name": json_name,
            "txt_name": txt_name,
            "srt_name": srt_name,
            "transcribe_seconds": transcribe_seconds,
            "provider_meta": provider_meta,
        }

    def build_manifest_payload(
        self,
        *,
        user_id: str,
        folder_name: str,
        safe_stem: str,
        prepared: PreparedAudio,
        transcript_paths: Dict[str, Any],
        elapsed: Dict[str, float],
    ) -> Dict[str, Any]:
        return {
            "folder_name": folder_name,
            "file_name": safe_stem,
            "user_id": user_id,
            "created_at": self._now_iso(),
            "updated_at": self._now_iso(),
            "status": {
                "transcribe": "done",
                "summarize": "pending",
                "visualize": "pending",
                "translate": "pending",
            },
            "files": {
                "audio": prepared.wav_name,
                "audio_denoised": prepared.denoised_wav_name if prepared.noise_reduction_applied else None,
                "transcript_txt": os.path.basename(transcript_paths["txt_name"]),
                "transcript_json": os.path.basename(transcript_paths["json_name"]),
                "transcript_srt": os.path.basename(transcript_paths["srt_name"]),
            },
            "audio_processing": {
                "noise_reduction_applied": prepared.noise_reduction_applied,
                "normalization_applied": True,
                "transcription_source": os.path.basename(prepared.audio_for_transcription),
                "provider": transcript_paths.get("provider_meta", {}).get("provider"),
                "fallback_used": bool(transcript_paths.get("provider_meta", {}).get("fallback_used")),
            },
            "elapsed": elapsed,
        }
