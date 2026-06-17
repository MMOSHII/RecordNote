from app.core.config import AppSettings, RuntimeConfigService
from app.services.estimate_service import EstimateService


def test_estimate_service_uses_cloud_rate_for_cloud_provider():
    config_service = RuntimeConfigService(
        AppSettings(
            estimates={
                "transcribe_sec_per_audio_min": 90,
                "transcribe_min_sec": 10,
                "denoise_sec_per_audio_min": 3,
                "summarize_ollama_sec_per_audio_min": 30,
                "summarize_cloud_sec_per_audio_min": 10,
                "summarize_min_sec": 5,
                "visualize_fixed_sec": 5,
                "visualize_sec_per_audio_min": 1,
                "translate_sec_per_audio_min": 15,
                "translate_min_sec": 3,
            }
        )
    )
    service = EstimateService(config_service)
    assert service.estimate_step_seconds("summarize", audio_duration_min=2.0, provider="gemini") == 20
    assert service.estimate_step_seconds("summarize", audio_duration_min=2.0, provider="ollama") == 60
