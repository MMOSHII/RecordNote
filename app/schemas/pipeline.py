from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field


class SummarizeRequest(BaseModel):
    google_token: str
    folder_name: str
    file_name: str
    provider: str = "ollama"
    model: Optional[str] = None
    api_key: Optional[str] = None


class VisualizeRequest(BaseModel):
    google_token: str
    folder_name: str
    file_name: str


class TranslateRequest(BaseModel):
    google_token: str
    folder_name: str
    file_name: str
    source_language: str
    target_language: str
    ct2_model: Optional[str] = None
    files: Optional[List[Literal["json", "txt", "summary_txt"]]] = None


class SaveTranscriptRequest(BaseModel):
    google_token: str
    folder_name: str
    file_name: str
    transcript_data: List[Dict[str, Any]] = Field(default_factory=list)


class DeleteJobsRequest(BaseModel):
    google_token: str
    folder_names: List[str]


class RenameTitleRequest(BaseModel):
    title: str = Field(min_length=1, max_length=120)


class RetranscribeRequest(BaseModel):
    google_token: str
    folder_name: str
    file_name: str
    transcribe_lang: Optional[str] = None


class ChunkedUploadInitRequest(BaseModel):
    google_token: str
    filename: str
    total_chunks: int
    file_size: Optional[int] = None
    transcribe_lang: Optional[str] = None


class ChunkedUploadCompleteRequest(BaseModel):
    google_token: str
    upload_id: str
    transcribe_lang: Optional[str] = None
    webhook_url: Optional[str] = None


class FlashcardsRequest(BaseModel):
    google_token: str
    folder_name: str
    file_name: str
    provider: str = "ollama"
    model: Optional[str] = None
    api_key: Optional[str] = None
    count: int = Field(default=10, ge=1, le=100)


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    google_token: str
    folder_name: str
    file_name: str
    question: str = Field(min_length=1)
    provider: str = "ollama"
    model: Optional[str] = None
    api_key: Optional[str] = None
    history: Optional[List[ChatMessage]] = None


class ParallelPipelineRequest(BaseModel):
    google_token: str
    folder_name: str
    file_name: str
    provider: str = "ollama"
    model: Optional[str] = None
    api_key: Optional[str] = None
    flashcard_count: int = Field(default=10, ge=1, le=100)
    run_summary: bool = True
    run_flashcards: bool = True
    run_visualization: bool = True
    fail_fast: bool = False
    timeout_seconds: Optional[int] = Field(default=None, ge=1, le=3600)


class ChatbotMessageRequest(BaseModel):
    google_token: Optional[str] = None
    session_id: Optional[str] = None
    question: str = Field(min_length=1, max_length=5000)
    provider: str = "ollama"
    model: Optional[str] = None
    api_key: Optional[str] = None
    context_window_chars: Optional[int] = Field(default=None, ge=1000, le=100000)


class ChatbotSessionCreateRequest(BaseModel):
    google_token: Optional[str] = None
    title: Optional[str] = Field(default=None, max_length=120)


class ShareCreateRequest(BaseModel):
    google_token: str
    folder_name: str
    expires_in_hours: Optional[int] = Field(default=None, ge=1, le=24 * 30)


class ShareCreateResponse(BaseModel):
    share_id: str
    public_url: str
    expires_at: Optional[str] = None


class ShareReadResponse(BaseModel):
    share_id: str
    metadata: Dict[str, Any]
    transcript: str
    summary: str
    visualization: Optional[str] = None
    flashcards: List[Dict[str, Any]] = Field(default_factory=list)
    expires_at: Optional[str] = None
