from app.api.config_routes import router as config_router
from app.api.routes.auth_routes import router as auth_router
from app.api.routes.capability_routes import router as capability_router
from app.api.routes.chatbot_routes import router as chatbot_router
from app.api.routes.chat_routes import router as chat_router
from app.api.routes.flashcard_routes import router as flashcard_router
from app.api.routes.history_routes import router as history_router
from app.api.routes.ollama_routes import router as ollama_router
from app.api.routes.share_routes import router as share_router
from app.api.routes.summary_routes import router as summary_router
from app.api.routes.stt_provider_routes import router as stt_provider_router
from app.api.routes.transcription_routes import router as transcription_router
from app.api.routes.translation_routes import router as translation_router
from app.api.routes.upload_routes import router as upload_router
from app.api.routes.visualization_routes import router as visualization_router

ALL_ROUTERS = [
    config_router,
    stt_provider_router,
    auth_router,
    capability_router,
    transcription_router,
    upload_router,
    translation_router,
    summary_router,
    visualization_router,
    flashcard_router,
    chatbot_router,
    chat_router,
    history_router,
    ollama_router,
    share_router,
]

__all__ = ["ALL_ROUTERS"]
