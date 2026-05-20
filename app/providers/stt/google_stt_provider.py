from __future__ import annotations

import base64
import json
import os
import urllib.request
from typing import Any, Dict, Optional

from app.core.stt_errors import STTProviderError
from app.providers.stt.base_stt_provider import BaseSTTProvider


class GoogleSttProvider(BaseSTTProvider):
    name = "google"
    is_local = False

    def transcribe(
        self,
        *,
        audio_path: str,
        json_path: str,
        lang: Optional[str],
        config: Dict[str, Any],
    ) -> Dict[str, Any]:
        api_key = config.get("api_key") or os.getenv(config.get("api_key_env") or "GOOGLE_SPEECH_API_KEY")
        api_key = self._require(api_key, provider=self.name, field_name="api_key")
        endpoint = (config.get("endpoint") or "https://speech.googleapis.com/v1/speech:recognize").rstrip("/")
        model = config.get("model") or "latest_long"
        timeout = int(config.get("timeout_seconds") or 300)
        language_code = (lang or "en-US").replace("_", "-")

        with open(audio_path, "rb") as handle:
            content = base64.b64encode(handle.read()).decode("utf-8")

        body = {
            "config": {
                "encoding": "LINEAR16",
                "sampleRateHertz": 16000,
                "languageCode": language_code,
                "model": model,
                "enableAutomaticPunctuation": True,
            },
            "audio": {"content": content},
        }

        request = urllib.request.Request(
            url=f"{endpoint}?key={api_key}",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except Exception as exc:
            raise STTProviderError(
                provider=self.name,
                message=f"Google STT request failed: {exc}",
            ) from exc

        results = payload.get("results") or []
        transcripts = []
        for item in results:
            alternatives = item.get("alternatives") or []
            if alternatives:
                transcripts.append((alternatives[0].get("transcript") or "").strip())
        text = " ".join(part for part in transcripts if part).strip()
        self._write_single_speaker_json(json_path, text, language_code)
        return {"provider": self.name, "model": model}
