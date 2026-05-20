from __future__ import annotations

import os
import subprocess
from typing import Any, Dict, Optional

from app.core.stt_errors import STTProviderError
from app.providers.stt.base_stt_provider import BaseSTTProvider


class WhisperCppProvider(BaseSTTProvider):
    name = "whisper_cpp"
    is_local = True

    def transcribe(
        self,
        *,
        audio_path: str,
        json_path: str,
        lang: Optional[str],
        config: Dict[str, Any],
    ) -> Dict[str, Any]:
        executable = config.get("endpoint") or os.getenv("WHISPER_CPP_EXECUTABLE", "whisper-cli")
        model = config.get("model") or os.getenv("WHISPER_CPP_MODEL", "")
        timeout = int(config.get("timeout_seconds") or 300)
        model = self._require(model, provider=self.name, field_name="model")

        output_prefix = os.path.splitext(json_path)[0]
        output_txt = f"{output_prefix}.txt"
        command = [
            executable,
            "-m",
            model,
            "-f",
            audio_path,
            "-otxt",
            "-of",
            output_prefix,
        ]
        if lang:
            command.extend(["-l", lang])

        try:
            subprocess.run(command, check=True, capture_output=True, timeout=timeout)
        except FileNotFoundError as exc:
            raise STTProviderError(
                provider=self.name,
                message="whisper.cpp executable not found. Set STT provider endpoint to whisper-cli path.",
                status_code=503,
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise STTProviderError(provider=self.name, message="whisper.cpp transcription timed out.") from exc
        except subprocess.CalledProcessError as exc:
            stderr = (exc.stderr or b"").decode("utf-8", errors="ignore").strip()
            raise STTProviderError(provider=self.name, message=f"whisper.cpp failed: {stderr or exc}") from exc

        try:
            with open(output_txt, "r", encoding="utf-8") as handle:
                text = handle.read().strip()
        except FileNotFoundError as exc:
            raise STTProviderError(
                provider=self.name,
                message="whisper.cpp did not produce a transcript output file.",
            ) from exc

        self._write_single_speaker_json(json_path, text, lang)
        return {"provider": self.name, "model": model}

    def healthcheck(self, *, config: Dict[str, Any]) -> tuple[bool, str]:
        executable = config.get("endpoint") or os.getenv("WHISPER_CPP_EXECUTABLE", "whisper-cli")
        if not executable:
            return False, "Executable path not configured"
        return True, "ok"
