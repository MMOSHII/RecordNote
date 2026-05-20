from __future__ import annotations

import os
from typing import Any, Dict, Optional

from app.providers.stt.base_stt_provider import BaseSTTProvider


class OpenAISttProvider(BaseSTTProvider):
    name = "openai"
    is_local = False

    def transcribe(
        self,
        *,
        audio_path: str,
        json_path: str,
        lang: Optional[str],
        config: Dict[str, Any],
    ) -> Dict[str, Any]:
        from openai import OpenAI

        api_key = config.get("api_key") or os.getenv(config.get("api_key_env") or "OPENAI_API_KEY")
        api_key = self._require(api_key, provider=self.name, field_name="api_key")
        model = config.get("model") or "gpt-4o-mini-transcribe"
        timeout = int(config.get("timeout_seconds") or 300)

        client = OpenAI(api_key=api_key)
        with open(audio_path, "rb") as audio_file:
            text = client.audio.transcriptions.create(
                model=model,
                file=audio_file,
                language=lang,
                response_format="text",
                timeout=timeout,
            )
        self._write_single_speaker_json(json_path, str(text), lang)
        return {"provider": self.name, "model": model}
