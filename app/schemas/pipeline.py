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
