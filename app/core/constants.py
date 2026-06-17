from __future__ import annotations

from typing import Dict, Final, Literal

UPLOADS_SUBDIR: Final[str] = "_uploads"
MAX_UPLOAD_CHUNKS: Final[int] = 10_000

CLOUD_PROVIDERS: Final[set[str]] = {"openai", "anthropic", "groq", "google", "gemini"}

ALL_ESTIMATE_STEPS: Final[list[str]] = ["transcribe", "summarize", "visualize", "translate"]

ALLOWED_AUDIO_EXTENSIONS: Final[set[str]] = {
    "mp3",
    "wav",
    "ogg",
    "oga",
    "flac",
    "aac",
    "m4a",
    "opus",
    "webm",
}

DISALLOWED_VIDEO_EXTENSIONS: Final[set[str]] = {
    "mp4",
    "m4v",
    "mov",
    "avi",
    "mkv",
    "mpeg",
    "mpg",
}

FileType = Literal[
    "audio",
    "summary_txt",
    "summary_html",
    "image",
    "transcript_txt",
    "transcript_json",
    "flashcards_json",
]

FILE_KEY_MAP: Final[Dict[str, str]] = {
    "audio": "audio",
    "summary_txt": "summary_txt",
    "summary_html": "summary_html",
    "image": "timeline_png",
    "transcript_txt": "transcript_txt",
    "transcript_json": "transcript_json",
    "flashcards_json": "flashcards_json",
}
