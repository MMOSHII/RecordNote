from __future__ import annotations

from typing import Any, Dict, Optional

from app.providers.stt.base_stt_provider import BaseSTTProvider


class FasterWhisperProvider(BaseSTTProvider):
    name = "faster_whisper"
    is_local = True

    def transcribe(
        self,
        *,
        audio_path: str,
        json_path: str,
        lang: Optional[str],
        config: Dict[str, Any],
    ) -> Dict[str, Any]:
        from app.utils import diarize_and_transcribe

        diarize_and_transcribe(audio_path, json_path, lang=lang)
        return {"provider": self.name}
