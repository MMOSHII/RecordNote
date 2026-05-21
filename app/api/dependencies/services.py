from __future__ import annotations

import logging

from app.core.database import AuthDatabase
from app.core.dependencies import get_config_service
from app.providers.google_provider import GoogleProvider
from app.providers.jwt_provider import JWTProvider
from app.repositories.refresh_token_repository import RefreshTokenRepository
from app.repositories.reset_token_repository import ResetTokenRepository
from app.repositories.session_repository import SessionRepository
from app.repositories.user_repository import UserRepository
from app.services.ai_inference_manager import AIInferenceManager
from app.services.ai_pipeline_orchestrator_service import AIPipelineOrchestratorService
from app.services.auth_service import AuthService, ModularAuthService
from app.services.chatbot_repository import ChatbotRepository
from app.services.chatbot_service import ChatbotService
from app.services.capability_validation_service import CapabilityValidationService
from app.services.chat_service import ChatService
from app.services.context_builder_service import ContextBuilderService
from app.services.conversation_memory_service import ConversationMemoryService
from app.services.email_service import EmailService
from app.services.estimate_service import EstimateService
from app.services.flashcard_service import FlashcardService
from app.services.google_auth_service import GoogleAuthService
from app.services.history_service import HistoryService
from app.services.manifest_service import ManifestService
from app.services.model_registry_service import ModelRegistryService
from app.services.ollama_runtime_service import OllamaRuntimeService
from app.services.password_service import PasswordService
from app.services.rename_service import RenameService
from app.services.processing_lock_service import ProcessingLockService
from app.services.session_service import SessionService
from app.services.share_repository import ShareRepository
from app.services.share_service import ShareService
from app.services.stt_provider_manager import STTProviderManager
from app.services.summary_service import SummaryService
from app.services.token_service import TokenService
from app.services.transcription_service import TranscriptionService
from app.services.translation_service import TranslationService
from app.services.upload_service import UploadService
from app.services.user_auth_service import UserAuthService
from app.services.username_service import UsernameService
from app.services.visualization_service import VisualizationService
from app.services.webhook_service import WebhookService

_logger = logging.getLogger(__name__)
_config_service = get_config_service()
_settings = _config_service.snapshot()

_manifest_service = ManifestService()
_rename_service = RenameService()
_webhook_service = WebhookService(_config_service)
_auth_service = AuthService(_config_service)
_estimate_service = EstimateService(_config_service)
_stt_provider_manager = STTProviderManager(_config_service)
_transcription_service = TranscriptionService(
    config_service=_config_service,
    manifest_service=_manifest_service,
    webhook_service=_webhook_service,
    stt_provider_manager=_stt_provider_manager,
    logger=_logger,
)
_upload_service = UploadService(
    _config_service,
    pipeline_service=_transcription_service.pipeline_service,
    manifest_service=_manifest_service,
    webhook_service=_webhook_service,
)
_translation_service = TranslationService(config_service=_config_service, manifest_service=_manifest_service)
_summary_service = SummaryService(config_service=_config_service, manifest_service=_manifest_service)
_visualization_service = VisualizationService(config_service=_config_service, manifest_service=_manifest_service)
_flashcard_service = FlashcardService(config_service=_config_service, manifest_service=_manifest_service)
_chat_service = ChatService(config_service=_config_service, manifest_service=_manifest_service)
_chatbot_repository = ChatbotRepository(config_service=_config_service)
_conversation_memory_service = ConversationMemoryService(repository=_chatbot_repository, rename_service=_rename_service)
_context_builder_service = ContextBuilderService(config_service=_config_service, manifest_service=_manifest_service)
_history_service = HistoryService(
    config_service=_config_service,
    manifest_service=_manifest_service,
    rename_service=_rename_service,
)
_share_repository = ShareRepository(config_service=_config_service, manifest_service=_manifest_service)
_share_service = ShareService(config_service=_config_service, share_repository=_share_repository, rename_service=_rename_service)
_ollama_runtime_service = OllamaRuntimeService(config_service=_config_service)
_processing_lock_service = ProcessingLockService()
_model_registry_service = ModelRegistryService()
_capability_validation_service = CapabilityValidationService(
    config_service=_config_service,
    stt_provider_manager=_stt_provider_manager,
    model_registry_service=_model_registry_service,
    processing_lock_service=_processing_lock_service,
)
_ai_inference_manager = AIInferenceManager(ollama_runtime_service=_ollama_runtime_service)
_ai_pipeline_orchestrator_service = AIPipelineOrchestratorService(
    config_service=_config_service,
    summary_service=_summary_service,
    flashcard_service=_flashcard_service,
    visualization_service=_visualization_service,
    ollama_runtime_service=_ollama_runtime_service,
    logger=_logger,
)
_chatbot_service = ChatbotService(
    context_builder_service=_context_builder_service,
    ai_inference_manager=_ai_inference_manager,
    conversation_memory_service=_conversation_memory_service,
)
_auth_db = AuthDatabase(_settings.auth_db_path)
_users_repo = UserRepository(_auth_db)
_refresh_repo = RefreshTokenRepository(_auth_db)
_reset_repo = ResetTokenRepository(_auth_db)
_session_repo = SessionRepository(_auth_db)
_password_service = PasswordService()
_username_service = UsernameService(_users_repo)
_jwt_provider = JWTProvider(
    secret=_settings.jwt_secret,
    algorithm=_settings.jwt_algorithm,
    expires_hours=_settings.jwt_expires_hours,
)
_google_provider = GoogleProvider()
_google_auth_service = GoogleAuthService(jwt_provider=_jwt_provider, google_provider=_google_provider)
_token_service = TokenService(
    jwt_provider=_jwt_provider,
    refresh_tokens=_refresh_repo,
    reset_tokens=_reset_repo,
    refresh_expires_days=_settings.refresh_token_expires_days,
    reset_expires_minutes=_settings.reset_token_expires_minutes,
)
_session_service = SessionService(sessions=_session_repo, refresh_tokens=_refresh_repo)
_email_service = EmailService(
    smtp_host=_settings.smtp_host,
    smtp_port=_settings.smtp_port,
    smtp_user=_settings.smtp_user,
    smtp_pass=_settings.smtp_pass,
    smtp_from=_settings.smtp_from,
    app_base_url=_settings.app_base_url,
    reset_token_expires_minutes=_settings.reset_token_expires_minutes,
    logger=_logger,
)
_modular_auth_service = ModularAuthService(
    users=_users_repo,
    passwords=_password_service,
    usernames=_username_service,
    tokens=_token_service,
    email_service=_email_service,
    sessions=_session_service,
    username_change_cooldown_days=_settings.username_change_cooldown_days,
    max_failed_logins=_settings.auth_max_failed_logins,
    lockout_minutes=_settings.auth_lockout_minutes,
    base_dir=_settings.base_dir,
)
_user_auth_service = UserAuthService(_modular_auth_service)


def get_auth_service() -> AuthService:
    return _auth_service


def get_user_auth_service() -> UserAuthService:
    return _user_auth_service


def get_auth_db() -> AuthDatabase:
    return _auth_db


def get_google_auth_service() -> GoogleAuthService:
    return _google_auth_service


def get_manifest_service() -> ManifestService:
    return _manifest_service


def get_webhook_service() -> WebhookService:
    return _webhook_service


def get_estimate_service() -> EstimateService:
    return _estimate_service


def get_transcription_service() -> TranscriptionService:
    return _transcription_service


def get_stt_provider_manager() -> STTProviderManager:
    return _stt_provider_manager


def get_upload_service() -> UploadService:
    return _upload_service


def get_translation_service() -> TranslationService:
    return _translation_service


def get_summary_service() -> SummaryService:
    return _summary_service


def get_visualization_service() -> VisualizationService:
    return _visualization_service


def get_flashcard_service() -> FlashcardService:
    return _flashcard_service


def get_chat_service() -> ChatService:
    return _chat_service


def get_history_service() -> HistoryService:
    return _history_service


def get_chatbot_service() -> ChatbotService:
    return _chatbot_service


def get_share_service() -> ShareService:
    return _share_service


def get_ollama_runtime_service() -> OllamaRuntimeService:
    return _ollama_runtime_service


def get_ai_pipeline_orchestrator_service() -> AIPipelineOrchestratorService:
    return _ai_pipeline_orchestrator_service


def get_processing_lock_service() -> ProcessingLockService:
    return _processing_lock_service


def get_model_registry_service() -> ModelRegistryService:
    return _model_registry_service


def get_capability_validation_service() -> CapabilityValidationService:
    return _capability_validation_service
