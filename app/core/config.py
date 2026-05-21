from __future__ import annotations

import json
import os
from pathlib import Path
from threading import RLock
from typing import Any, Dict, Optional

from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, Field, ValidationError


class EstimateRates(BaseModel):
    model_config = ConfigDict(extra="forbid")

    transcribe_sec_per_audio_min: float = 90.0
    transcribe_min_sec: float = 10.0
    denoise_sec_per_audio_min: float = 3.0
    summarize_ollama_sec_per_audio_min: float = 30.0
    summarize_cloud_sec_per_audio_min: float = 10.0
    summarize_min_sec: float = 5.0
    visualize_fixed_sec: float = 5.0
    visualize_sec_per_audio_min: float = 1.0
    translate_sec_per_audio_min: float = 15.0
    translate_min_sec: float = 3.0


class AppSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    app_env: str = "development"
    base_dir: str = "Data"
    google_client_id: Optional[str] = None
    webhook_secret: Optional[str] = None
    api_tokens: str = ""
    auth_db_path: str = "auth.db"
    jwt_secret: str = ""
    jwt_algorithm: str = "HS256"
    jwt_expires_hours: int = 30 * 24
    refresh_token_expires_days: int = 90
    reset_token_expires_minutes: int = 60
    username_change_cooldown_days: int = 30
    auth_max_failed_logins: int = 5
    auth_lockout_minutes: int = 15
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_pass: str = ""
    smtp_from: str = "noreply@example.com"
    app_base_url: str = "http://localhost:5173"

    cors_allow_origins: list[str] = Field(default_factory=lambda: [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ])
    cors_allow_credentials: bool = True
    cors_allow_methods: list[str] = Field(default_factory=lambda: ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
    cors_allow_headers: list[str] = Field(default_factory=lambda: ["Authorization", "Content-Type", "Accept", "Origin", "X-Requested-With"])
    cors_expose_headers: list[str] = Field(default_factory=list)
    cors_max_age: int = 600

    speech_band_low_hz: int = 80
    speech_band_high_hz: int = 7800
    noise_floor_db: int = -25

    config_store_path: str = "config/runtime_config.json"
    config_admin_token: str = ""

    rate_limit_enabled: bool = True
    rate_limit_requests_per_minute: int = 120
    share_url_secret: str = ""
    share_default_expiry_hours: int = 72
    llm_provider: str = "ollama"
    llm_model: str = ""
    llm_api_key: str = ""
    ollama_max_concurrency: int = 1
    ollama_task_timeout_seconds: int = 600
    ollama_lightweight_mode: bool = False
    pipeline_worker_count: int = 1
    pipeline_queue_maxsize: int = 32
    pipeline_stage_max_concurrency: int = 2
    pipeline_task_timeout_seconds: int = 900
    pipeline_retry_attempts: int = 2
    pipeline_retry_backoff_seconds: float = 0.5
    pipeline_lightweight_mode: bool = False
    stt_active_provider: str = "faster_whisper"
    stt_fallback_providers: list[str] = Field(default_factory=lambda: [
        "whisper_cpp",
        "local_transformer",
        "openai",
        "google",
    ])
    stt_retry_attempts: int = 1
    stt_retry_backoff_seconds: float = 0.2
    stt_request_timeout_seconds: int = 600
    stt_providers: Dict[str, Dict[str, Any]] = Field(default_factory=dict)
    performance_device_tier: str = "mid"
    performance_auto_tier: bool = True
    upload_chunk_size_mb: int = 2
    processing_quality: str = "balanced"

    log_level: str = "INFO"
    log_json: bool = True
    log_file_path: str = "logs/recordnote.log"
    log_max_bytes: int = 5_242_880
    log_backup_count: int = 5

    estimates: EstimateRates = Field(default_factory=EstimateRates)


class RuntimeConfigService:
    """Thread-safe runtime config with JSON persistence and schema validation."""

    def __init__(self, settings: AppSettings):
        self._lock = RLock()
        self._settings = settings
        self._defaults = settings.model_copy(deep=True)
        self._path = Path(settings.config_store_path)

    @classmethod
    def from_sources(cls) -> "RuntimeConfigService":
        load_dotenv()
        env_settings = _load_from_env()
        service = cls(env_settings)
        service.load_persisted(overwrite=True)
        return service

    def snapshot(self) -> AppSettings:
        with self._lock:
            return self._settings.model_copy(deep=True)

    def to_public_dict(self) -> Dict[str, Any]:
        data = self.snapshot().model_dump()
        data["config_admin_token"] = _mask_secret(data.get("config_admin_token"))
        data["webhook_secret"] = _mask_secret(data.get("webhook_secret"))
        data["api_tokens"] = "[configured]" if data.get("api_tokens") else ""
        data["llm_api_key_configured"] = bool(data.get("llm_api_key"))
        data["llm_api_key"] = "***" if data.get("llm_api_key") else ""
        data["stt_providers"] = _sanitize_stt_provider_configs(data.get("stt_providers") or {})
        return data

    def update(self, patch: Dict[str, Any]) -> AppSettings:
        with self._lock:
            merged = self._settings.model_dump()
            merged = _deep_merge(merged, patch)
            updated = AppSettings.model_validate(merged)
            self._settings = updated
            self._persist_locked()
            return updated.model_copy(deep=True)

    def load_persisted(self, overwrite: bool = True) -> AppSettings:
        with self._lock:
            if not self._path.exists():
                return self._settings.model_copy(deep=True)
            with self._path.open("r", encoding="utf-8") as fh:
                payload = json.load(fh)
            if overwrite:
                self._settings = AppSettings.model_validate(payload)
            return self._settings.model_copy(deep=True)

    def reload(self) -> AppSettings:
        return self.load_persisted(overwrite=True)

    def reset_to_defaults(self) -> AppSettings:
        with self._lock:
            self._settings = self._defaults.model_copy(deep=True)
            self._persist_locked()
            return self._settings.model_copy(deep=True)

    def _persist_locked(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._path.open("w", encoding="utf-8") as fh:
            json.dump(self._settings.model_dump(), fh, ensure_ascii=False, indent=2)


def _load_from_env() -> AppSettings:
    try:
        settings = AppSettings(
            app_env=(os.getenv("APP_ENV") or os.getenv("ENVIRONMENT") or "development").strip().lower(),
            base_dir=os.getenv("BASE_DIR", "Data"),
            google_client_id=os.getenv("GOOGLE_CLIENT_ID"),
            webhook_secret=os.getenv("WEBHOOK_SECRET"),
            api_tokens=os.getenv("API_TOKENS", ""),
            auth_db_path=os.getenv("AUTH_DB_PATH", "auth.db"),
            jwt_secret=os.getenv("JWT_SECRET", ""),
            jwt_algorithm=os.getenv("JWT_ALGORITHM", "HS256"),
            jwt_expires_hours=int(os.getenv("JWT_EXPIRES_HOURS", str(30 * 24))),
            refresh_token_expires_days=int(os.getenv("REFRESH_TOKEN_EXPIRES_DAYS", "90")),
            reset_token_expires_minutes=int(os.getenv("RESET_TOKEN_EXPIRES_MINUTES", "60")),
            username_change_cooldown_days=int(os.getenv("USERNAME_CHANGE_COOLDOWN_DAYS", "30")),
            auth_max_failed_logins=int(os.getenv("AUTH_MAX_FAILED_LOGINS", "5")),
            auth_lockout_minutes=int(os.getenv("AUTH_LOCKOUT_MINUTES", "15")),
            smtp_host=os.getenv("SMTP_HOST", ""),
            smtp_port=int(os.getenv("SMTP_PORT", "587")),
            smtp_user=os.getenv("SMTP_USER", ""),
            smtp_pass=os.getenv("SMTP_PASS", ""),
            smtp_from=os.getenv("SMTP_FROM", "noreply@example.com"),
            app_base_url=os.getenv("APP_BASE_URL", "http://localhost:5173"),
            cors_allow_origins=_parse_csv("CORS_ALLOW_ORIGINS", [
                "http://localhost:3000",
                "http://127.0.0.1:3000",
                "http://localhost:4173",
                "http://127.0.0.1:4173",
                "http://localhost:5173",
                "http://127.0.0.1:5173",
            ]),
            cors_allow_credentials=_parse_bool("CORS_ALLOW_CREDENTIALS", True),
            cors_allow_methods=_parse_csv("CORS_ALLOW_METHODS", ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]),
            cors_allow_headers=_parse_csv("CORS_ALLOW_HEADERS", ["Authorization", "Content-Type", "Accept", "Origin", "X-Requested-With"]),
            cors_expose_headers=_parse_csv("CORS_EXPOSE_HEADERS", []),
            cors_max_age=int(os.getenv("CORS_MAX_AGE", "600")),
            speech_band_low_hz=int(os.getenv("SPEECH_BAND_LOW_HZ", "80")),
            speech_band_high_hz=int(os.getenv("SPEECH_BAND_HIGH_HZ", "7800")),
            noise_floor_db=int(os.getenv("NOISE_FLOOR_DB", "-25")),
            config_store_path=os.getenv("CONFIG_STORE_PATH", "config/runtime_config.json"),
            config_admin_token=os.getenv("CONFIG_ADMIN_TOKEN", ""),
            rate_limit_enabled=_parse_bool("RATE_LIMIT_ENABLED", True),
            rate_limit_requests_per_minute=int(os.getenv("RATE_LIMIT_REQUESTS_PER_MINUTE", "120")),
            share_url_secret=os.getenv("SHARE_URL_SECRET", ""),
            share_default_expiry_hours=int(os.getenv("SHARE_DEFAULT_EXPIRY_HOURS", "72")),
            llm_provider=os.getenv("LLM_PROVIDER", "ollama"),
            llm_model=os.getenv("LLM_MODEL", ""),
            llm_api_key=os.getenv("LLM_API_KEY", ""),
            ollama_max_concurrency=int(os.getenv("OLLAMA_MAX_CONCURRENCY", "1")),
            ollama_task_timeout_seconds=int(os.getenv("OLLAMA_TASK_TIMEOUT_SECONDS", "600")),
            ollama_lightweight_mode=_parse_bool("OLLAMA_LIGHTWEIGHT_MODE", False),
            pipeline_worker_count=int(os.getenv("PIPELINE_WORKER_COUNT", "1")),
            pipeline_queue_maxsize=int(os.getenv("PIPELINE_QUEUE_MAXSIZE", "32")),
            pipeline_stage_max_concurrency=int(os.getenv("PIPELINE_STAGE_MAX_CONCURRENCY", "2")),
            pipeline_task_timeout_seconds=int(os.getenv("PIPELINE_TASK_TIMEOUT_SECONDS", "900")),
            pipeline_retry_attempts=int(os.getenv("PIPELINE_RETRY_ATTEMPTS", "2")),
            pipeline_retry_backoff_seconds=float(os.getenv("PIPELINE_RETRY_BACKOFF_SECONDS", "0.5")),
            pipeline_lightweight_mode=_parse_bool("PIPELINE_LIGHTWEIGHT_MODE", False),
            stt_active_provider=os.getenv("STT_ACTIVE_PROVIDER", "faster_whisper"),
            stt_fallback_providers=_parse_csv(
                "STT_FALLBACK_PROVIDERS",
                ["whisper_cpp", "local_transformer", "openai", "google"],
            ),
            stt_retry_attempts=int(os.getenv("STT_RETRY_ATTEMPTS", "1")),
            stt_retry_backoff_seconds=float(os.getenv("STT_RETRY_BACKOFF_SECONDS", "0.2")),
            stt_request_timeout_seconds=int(os.getenv("STT_REQUEST_TIMEOUT_SECONDS", "600")),
            stt_providers=_default_stt_provider_configs(),
            performance_device_tier=os.getenv("PERFORMANCE_DEVICE_TIER", "mid"),
            performance_auto_tier=_parse_bool("PERFORMANCE_AUTO_TIER", True),
            upload_chunk_size_mb=int(os.getenv("UPLOAD_CHUNK_SIZE_MB", "2")),
            processing_quality=os.getenv("PROCESSING_QUALITY", "balanced"),
            log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
            log_json=_parse_bool("LOG_JSON", True),
            log_file_path=os.getenv("LOG_FILE_PATH", "logs/recordnote.log"),
            log_max_bytes=int(os.getenv("LOG_MAX_BYTES", "5242880")),
            log_backup_count=int(os.getenv("LOG_BACKUP_COUNT", "5")),
            estimates=EstimateRates(
                transcribe_sec_per_audio_min=float(os.getenv("ESTIMATE_TRANSCRIBE_RATE", "90")),
                transcribe_min_sec=float(os.getenv("ESTIMATE_TRANSCRIBE_MIN", "10")),
                denoise_sec_per_audio_min=float(os.getenv("ESTIMATE_DENOISE_RATE", "3")),
                summarize_ollama_sec_per_audio_min=float(os.getenv("ESTIMATE_SUMMARIZE_OLLAMA_RATE", "30")),
                summarize_cloud_sec_per_audio_min=float(os.getenv("ESTIMATE_SUMMARIZE_CLOUD_RATE", "10")),
                summarize_min_sec=float(os.getenv("ESTIMATE_SUMMARIZE_MIN", "5")),
                visualize_fixed_sec=float(os.getenv("ESTIMATE_VISUALIZE_FIXED", "5")),
                visualize_sec_per_audio_min=float(os.getenv("ESTIMATE_VISUALIZE_RATE", "1")),
                translate_sec_per_audio_min=float(os.getenv("ESTIMATE_TRANSLATE_RATE", "15")),
                translate_min_sec=float(os.getenv("ESTIMATE_TRANSLATE_MIN", "3")),
            ),
        )
        return _apply_performance_tier(settings)
    except ValidationError as exc:
        raise RuntimeError(f"Invalid configuration: {exc}") from exc


def _parse_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    value = raw.strip().lower()
    if value in {"1", "true", "yes", "on"}:
        return True
    if value in {"0", "false", "no", "off"}:
        return False
    raise RuntimeError(f"{name} must be boolean")


def _parse_csv(name: str, default: list[str]) -> list[str]:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return list(default)
    return [item.strip() for item in raw.split(",") if item.strip()]


def _deep_merge(base: Dict[str, Any], patch: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(base)
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def _mask_secret(value: Optional[str]) -> str:
    if not value:
        return ""
    return "***" + value[-4:]


def _sanitize_stt_provider_configs(providers: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    redacted: Dict[str, Dict[str, Any]] = {}
    for name, cfg in providers.items():
        item = dict(cfg or {})
        has_key = bool(item.get("api_key")) or bool(item.get("api_key_env"))
        item["api_key"] = "***" if has_key else ""
        item["api_key_configured"] = has_key
        redacted[name] = item
    return redacted


def _default_stt_provider_configs() -> Dict[str, Dict[str, Any]]:
    return {
        "faster_whisper": {
            "enabled": _parse_bool("STT_PROVIDER_FASTER_WHISPER_ENABLED", True),
            "priority": int(os.getenv("STT_PROVIDER_FASTER_WHISPER_PRIORITY", "10")),
            "model": os.getenv("STT_PROVIDER_FASTER_WHISPER_MODEL", "medium"),
            "timeout_seconds": int(os.getenv("STT_PROVIDER_FASTER_WHISPER_TIMEOUT_SECONDS", "600")),
            "concurrency_limit": int(os.getenv("STT_PROVIDER_FASTER_WHISPER_CONCURRENCY_LIMIT", "1")),
        },
        "whisper_cpp": {
            "enabled": _parse_bool("STT_PROVIDER_WHISPER_CPP_ENABLED", False),
            "priority": int(os.getenv("STT_PROVIDER_WHISPER_CPP_PRIORITY", "20")),
            "model": os.getenv("STT_PROVIDER_WHISPER_CPP_MODEL", ""),
            "endpoint": os.getenv("WHISPER_CPP_EXECUTABLE", "whisper-cli"),
            "timeout_seconds": int(os.getenv("STT_PROVIDER_WHISPER_CPP_TIMEOUT_SECONDS", "600")),
            "concurrency_limit": int(os.getenv("STT_PROVIDER_WHISPER_CPP_CONCURRENCY_LIMIT", "1")),
        },
        "local_transformer": {
            "enabled": _parse_bool("STT_PROVIDER_LOCAL_TRANSFORMER_ENABLED", False),
            "priority": int(os.getenv("STT_PROVIDER_LOCAL_TRANSFORMER_PRIORITY", "30")),
            "model": os.getenv("STT_PROVIDER_LOCAL_TRANSFORMER_MODEL", "openai/whisper-small"),
            "timeout_seconds": int(os.getenv("STT_PROVIDER_LOCAL_TRANSFORMER_TIMEOUT_SECONDS", "600")),
            "concurrency_limit": int(os.getenv("STT_PROVIDER_LOCAL_TRANSFORMER_CONCURRENCY_LIMIT", "1")),
        },
        "openai": {
            "enabled": _parse_bool("STT_PROVIDER_OPENAI_ENABLED", False),
            "priority": int(os.getenv("STT_PROVIDER_OPENAI_PRIORITY", "40")),
            "model": os.getenv("STT_PROVIDER_OPENAI_MODEL", "gpt-4o-mini-transcribe"),
            "endpoint": os.getenv("STT_PROVIDER_OPENAI_ENDPOINT", ""),
            "api_key": os.getenv("STT_PROVIDER_OPENAI_API_KEY", ""),
            "api_key_env": os.getenv("STT_PROVIDER_OPENAI_API_KEY_ENV", "OPENAI_API_KEY"),
            "timeout_seconds": int(os.getenv("STT_PROVIDER_OPENAI_TIMEOUT_SECONDS", "180")),
            "concurrency_limit": int(os.getenv("STT_PROVIDER_OPENAI_CONCURRENCY_LIMIT", "4")),
        },
        "google": {
            "enabled": _parse_bool("STT_PROVIDER_GOOGLE_ENABLED", False),
            "priority": int(os.getenv("STT_PROVIDER_GOOGLE_PRIORITY", "50")),
            "model": os.getenv("STT_PROVIDER_GOOGLE_MODEL", "latest_long"),
            "endpoint": os.getenv("STT_PROVIDER_GOOGLE_ENDPOINT", "https://speech.googleapis.com/v1/speech:recognize"),
            "api_key": os.getenv("STT_PROVIDER_GOOGLE_API_KEY", ""),
            "api_key_env": os.getenv("STT_PROVIDER_GOOGLE_API_KEY_ENV", "GOOGLE_SPEECH_API_KEY"),
            "timeout_seconds": int(os.getenv("STT_PROVIDER_GOOGLE_TIMEOUT_SECONDS", "180")),
            "concurrency_limit": int(os.getenv("STT_PROVIDER_GOOGLE_CONCURRENCY_LIMIT", "4")),
        },
    }


def _detected_device_tier() -> str:
    cpu_count = os.cpu_count() or 2
    if cpu_count <= 2:
        return "low"
    if cpu_count <= 4:
        return "mid_low"
    if cpu_count <= 8:
        return "mid"
    if cpu_count <= 12:
        return "mid_high"
    return "high"


def _apply_performance_tier(settings: AppSettings) -> AppSettings:
    tier = (settings.performance_device_tier or "mid").strip().lower()
    if settings.performance_auto_tier:
        tier = _detected_device_tier()
    profiles = {
        "low": {"workers": 1, "queue": 8, "stage": 1, "chunk_mb": 1, "quality": "fast"},
        "mid_low": {"workers": 1, "queue": 16, "stage": 1, "chunk_mb": 2, "quality": "balanced_low"},
        "mid": {"workers": 1, "queue": 32, "stage": 2, "chunk_mb": 2, "quality": "balanced"},
        "mid_high": {"workers": 2, "queue": 48, "stage": 3, "chunk_mb": 4, "quality": "balanced_high"},
        "high": {"workers": 3, "queue": 64, "stage": 4, "chunk_mb": 8, "quality": "high"},
    }
    profile = profiles.get(tier, profiles["mid"])
    settings.performance_device_tier = tier
    settings.pipeline_worker_count = max(1, int(profile["workers"]))
    settings.pipeline_queue_maxsize = max(1, int(profile["queue"]))
    settings.pipeline_stage_max_concurrency = max(1, int(profile["stage"]))
    settings.upload_chunk_size_mb = max(1, int(profile["chunk_mb"]))
    settings.processing_quality = str(profile["quality"])

    if tier == "low":
        for name in ("faster_whisper", "whisper_cpp", "local_transformer"):
            if name in settings.stt_providers:
                settings.stt_providers[name]["enabled"] = False
    elif tier == "mid_low":
        if "faster_whisper" in settings.stt_providers:
            settings.stt_providers["faster_whisper"]["model"] = "base"
            settings.stt_providers["faster_whisper"]["concurrency_limit"] = 1
    elif tier in {"mid_high", "high"}:
        if "faster_whisper" in settings.stt_providers:
            settings.stt_providers["faster_whisper"]["concurrency_limit"] = 2 if tier == "mid_high" else 4
    return settings
