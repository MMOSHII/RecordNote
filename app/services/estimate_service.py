from __future__ import annotations

from app.core.config import RuntimeConfigService
from app.core.constants import CLOUD_PROVIDERS


class EstimateService:
    def __init__(self, config_service: RuntimeConfigService):
        self._config_service = config_service

    @staticmethod
    def format_duration(seconds: float) -> str:
        seconds = max(0.0, seconds)
        if seconds < 60:
            return f"~{int(seconds)} sec"
        minutes = int(seconds // 60)
        secs = int(seconds % 60)
        if secs == 0:
            return f"~{minutes} min"
        return f"~{minutes} min {secs} sec"

    def estimate_step_seconds(self, step: str, audio_duration_min: float, provider: str = "ollama") -> float:
        rates = self._config_service.snapshot().estimates.model_dump()
        if step == "transcribe":
            raw = rates["transcribe_sec_per_audio_min"] * audio_duration_min
            raw += rates["denoise_sec_per_audio_min"] * audio_duration_min
            return max(rates["transcribe_min_sec"], raw)
        if step == "summarize":
            rate_key = (
                "summarize_cloud_sec_per_audio_min"
                if provider.lower() in CLOUD_PROVIDERS
                else "summarize_ollama_sec_per_audio_min"
            )
            raw = rates[rate_key] * audio_duration_min
            return max(rates["summarize_min_sec"], raw)
        if step == "visualize":
            return rates["visualize_fixed_sec"] + rates["visualize_sec_per_audio_min"] * audio_duration_min
        if step == "translate":
            raw = rates["translate_sec_per_audio_min"] * audio_duration_min
            return max(rates["translate_min_sec"], raw)
        return 0.0
