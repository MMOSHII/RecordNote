from __future__ import annotations

import logging

from app.core.dependencies import get_config_service
from app.services.auth_service import AuthService
from app.services.ai_inference_manager import AIInferenceManager
from app.services.chatbot_repository import ChatbotRepository
from app.services.chatbot_service import ChatbotService
from app.services.chat_service import ChatService
from app.services.context_builder_service import ContextBuilderService
from app.services.conversation_memory_service import ConversationMemoryService
from app.services.estimate_service import EstimateService
from app.services.flashcard_service import FlashcardService
from app.services.history_service import HistoryService
from app.services.manifest_service import ManifestService
from app.services.ollama_runtime_service import OllamaRuntimeService
from app.services.share_repository import ShareRepository
from app.services.share_service import ShareService
from app.services.summary_service import SummaryService
from app.services.transcription_service import TranscriptionService
from app.services.translation_service import TranslationService
from app.services.upload_service import UploadService
from app.services.user_auth_service import UserAuthService
from app.services.visualization_service import VisualizationService
from app.services.webhook_service import WebhookService

_logger = logging.getLogger(__name__)
_config_service = get_config_service()

_manifest_service = ManifestService()
_webhook_service = WebhookService(_config_service)
_auth_service = AuthService(_config_service)
_estimate_service = EstimateService(_config_service)
_transcription_service = TranscriptionService(
    config_service=_config_service,
    manifest_service=_manifest_service,
    webhook_service=_webhook_service,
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
_conversation_memory_service = ConversationMemoryService(repository=_chatbot_repository)
_context_builder_service = ContextBuilderService(config_service=_config_service, manifest_service=_manifest_service)
_history_service = HistoryService(config_service=_config_service, manifest_service=_manifest_service)
_share_repository = ShareRepository(config_service=_config_service, manifest_service=_manifest_service)
_share_service = ShareService(config_service=_config_service, share_repository=_share_repository)
_ollama_runtime_service = OllamaRuntimeService(config_service=_config_service)
_ai_inference_manager = AIInferenceManager(ollama_runtime_service=_ollama_runtime_service)
_chatbot_service = ChatbotService(
    context_builder_service=_context_builder_service,
    ai_inference_manager=_ai_inference_manager,
    conversation_memory_service=_conversation_memory_service,
)
_user_auth_service = UserAuthService()


def get_auth_service() -> AuthService:
    return _auth_service


def get_user_auth_service() -> UserAuthService:
    return _user_auth_service


def get_manifest_service() -> ManifestService:
    return _manifest_service


def get_webhook_service() -> WebhookService:
    return _webhook_service


def get_estimate_service() -> EstimateService:
    return _estimate_service


def get_transcription_service() -> TranscriptionService:
    return _transcription_service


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
