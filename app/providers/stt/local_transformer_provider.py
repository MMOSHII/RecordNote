from __future__ import annotations

from typing import Any, Dict, Optional

from app.providers.stt.base_stt_provider import BaseSTTProvider


class WhisperLocalTransformerProvider(BaseSTTProvider):
    name = "local_transformer"
    is_local = True
    _pipelines: dict[str, Any] = {}

    def _get_pipeline(self, model_name: str):
        if model_name not in self._pipelines:
            from transformers import pipeline

            self._pipelines[model_name] = pipeline(
                task="automatic-speech-recognition",
                model=model_name,
                device=-1,
            )
        return self._pipelines[model_name]

    def transcribe(
        self,
        *,
        audio_path: str,
        json_path: str,
        lang: Optional[str],
        config: Dict[str, Any],
    ) -> Dict[str, Any]:
        model = config.get("model") or "openai/whisper-small"
        pipe = self._get_pipeline(model)
        result = pipe(audio_path)
        text = result.get("text", "") if isinstance(result, dict) else str(result)
        self._write_single_speaker_json(json_path, text, lang)
        return {"provider": self.name, "model": model}
