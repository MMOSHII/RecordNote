from __future__ import annotations


def transcribe_audio_to_text(*args, **kwargs):
    from .transcribe import transcribe_audio_to_text as _impl

    return _impl(*args, **kwargs)


def transcribe_wav_segment(*args, **kwargs):
    from .transcribe import transcribe_wav_segment as _impl

    return _impl(*args, **kwargs)


def detect_dominant_language(*args, **kwargs):
    from .transcribe import detect_dominant_language as _impl

    return _impl(*args, **kwargs)


def diarize_and_transcribe(*args, **kwargs):
    from .speaker_diarization import diarize_and_transcribe as _impl

    return _impl(*args, **kwargs)


def make_provider(*args, **kwargs):
    from .summarize_conv import make_provider as _impl

    return _impl(*args, **kwargs)


def load_transcript(*args, **kwargs):
    from .summarize_conv import load_transcript as _impl

    return _impl(*args, **kwargs)


def summarize_pipeline(*args, **kwargs):
    from .summarize_conv import summarize_pipeline as _impl

    return _impl(*args, **kwargs)


def save_results(*args, **kwargs):
    from .summarize_conv import save_results as _impl

    return _impl(*args, **kwargs)


def translate_json_transcript(*args, **kwargs):
    from .translate import translate_json_transcript as _impl

    return _impl(*args, **kwargs)


def translate_plain_text_file(*args, **kwargs):
    from .translate import translate_plain_text_file as _impl

    return _impl(*args, **kwargs)


def get_translator(*args, **kwargs):
    from .translate import get_translator as _impl

    return _impl(*args, **kwargs)


def build_timestamped_context(*args, **kwargs):
    from .flashcards import build_timestamped_context as _impl

    return _impl(*args, **kwargs)


def generate_flashcards(*args, **kwargs):
    from .flashcards import generate_flashcards as _impl

    return _impl(*args, **kwargs)


def chat_with_transcript(*args, **kwargs):
    from .chatbot import chat_with_transcript as _impl

    return _impl(*args, **kwargs)

__all__ = [
    "transcribe_audio_to_text",
    "transcribe_wav_segment",
    "detect_dominant_language",
    "diarize_and_transcribe",
    "make_provider",
    "load_transcript",
    "summarize_pipeline",
    "save_results",
    "translate_json_transcript",
    "translate_plain_text_file",
    "get_translator",
    "build_timestamped_context",
    "generate_flashcards",
    "chat_with_transcript",
]
