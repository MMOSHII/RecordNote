from faster_whisper import WhisperModel
from huggingface_hub import snapshot_download

import json
import os
import numpy as np
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# ──────────────────────────────────────────────
# Configuration
# ──────────────────────────────────────────────

# Use "base" for speed, "small" for better accuracy, "medium" if you have ≥16 GB RAM.
MODEL_SIZE = "medium"
MODEL_DIR = f"models/faster-whisper-{MODEL_SIZE}"
REPO_ID = f"Systran/faster-whisper-{MODEL_SIZE}"

# Use ~physical core count (not logical/hyper-threaded).
# 0 = let CTranslate2 auto-detect.
CPU_THREADS = max(1, os.cpu_count() // 2) if os.cpu_count() else 4

# Set thread limits *before* any heavy library import
os.environ["OMP_NUM_THREADS"] = str(CPU_THREADS)
os.environ["MKL_NUM_THREADS"] = str(CPU_THREADS)

# ──────────────────────────────────────────────
# Singleton model loader
# ──────────────────────────────────────────────
_model: WhisperModel | None = None


def get_model() -> WhisperModel:
    """Return a cached WhisperModel instance (loaded once)."""
    global _model
    if _model is None:
        ensure_model()
        _model = WhisperModel(
            MODEL_DIR,
            device="cpu",
            compute_type="int8",       # quantised — fastest on CPU
            cpu_threads=CPU_THREADS,    # explicit thread control
        )
    return _model


def ensure_model() -> None:
    """Download the model from Hugging Face if it isn't cached locally."""
    if not os.path.exists(MODEL_DIR) or not os.listdir(MODEL_DIR):
        print(f"Model '{MODEL_SIZE}' not found locally. Downloading…")
        snapshot_download(
            repo_id=REPO_ID,
            local_dir=MODEL_DIR,
            local_dir_use_symlinks=False,
        )
        print("Model downloaded successfully.")


def transcribe_audio_to_text(file_path: str, lang: str = "id") -> str:
    """
    Backwards-compatible: transcribe a whole file and return timestamped text lines.
    """
    model = get_model()

    segments, info = model.transcribe(
        file_path,
        language=lang,
        beam_size=1,
        vad_filter=True,
        vad_parameters=dict(min_silence_duration_ms=500),
        condition_on_previous_text=False,
    )

    print(
        f"Detected language: {info.language} "
        f"(probability {info.language_probability:.2%})"
    )

    lines: list[str] = []
    for seg in segments:
        text = seg.text.strip()
        lines.append(f"[{seg.start:.2f}s → {seg.end:.2f}s] {text}")
    return "\n".join(lines)


def transcribe_wav_segment(
    wav: np.ndarray,
    sr: int,
    *,
    lang: Optional[str] = "id",
    prompt: Optional[str] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """
    Transcribe an in-memory audio segment, returning:
      - whisper_segments: list of {start, end, text} (times are relative to this segment)
      - info: dict {language, language_probability, duration} (best-effort)

    faster-whisper accepts a float32 numpy array at 16 kHz directly,
    eliminating the per-segment temp-file write/read round-trip.
    """
    model = get_model()

    audio = wav.astype(np.float32)

    segments, info = model.transcribe(
        audio,
        language=lang,
        beam_size=5,
        # VAD is already applied externally before reaching this function.
        # Enabling it again on short chunks confuses Whisper and causes hallucinations.
        vad_filter=False,
        condition_on_previous_text=False,
        initial_prompt=prompt,
        # ── Anti-hallucination guards ────────────────────────────────────────
        # Suppress segments where Whisper is not confident there is real speech.
        no_speech_threshold=0.6,
        # Suppress blank / whitespace-only outputs.
        suppress_blank=True,
        # Reject outputs with a high compression ratio – a reliable signal that
        # Whisper is looping / hallucinating repetitive tokens.  Whisper's own
        # default is 2.4; 2.0 is slightly stricter to catch repetitive patterns
        # earlier on short segments where hallucination risk is highest.
        compression_ratio_threshold=2.0,
        # Reject outputs where the average log-probability is too low.
        log_prob_threshold=-0.7,
        # Temperature schedule: start greedy, fall back to sampling if a
        # hallucination-indicating heuristic triggers.
        temperature=[0.0, 0.2, 0.4, 0.6, 0.8, 1.0],
    )

    out: List[Dict[str, Any]] = []
    for seg in segments:
        out.append(
            {
                "start": float(seg.start),
                "end": float(seg.end),
                "text": seg.text.strip(),
            }
        )

    info_dict = {
        "language": getattr(info, "language", None),
        "language_probability": float(getattr(info, "language_probability", 0.0)),
        "duration": float(getattr(info, "duration", 0.0)),
    }
    return out, info_dict


# ──────────────────────────────────────────────
# Language detection helpers
# ──────────────────────────────────────────────

# Maps Whisper / faster-whisper ISO-639-1 codes to full language names.
WHISPER_LANGUAGE_NAMES: Dict[str, str] = {
    "af": "Afrikaans",
    "am": "Amharic",
    "ar": "Arabic",
    "az": "Azerbaijani",
    "be": "Belarusian",
    "bg": "Bulgarian",
    "bn": "Bengali",
    "bs": "Bosnian",
    "ca": "Catalan",
    "cs": "Czech",
    "cy": "Welsh",
    "da": "Danish",
    "de": "German",
    "el": "Greek",
    "en": "English",
    "es": "Spanish",
    "et": "Estonian",
    "fa": "Persian",
    "fi": "Finnish",
    "fr": "French",
    "gl": "Galician",
    "ha": "Hausa",
    "he": "Hebrew",
    "hi": "Hindi",
    "hr": "Croatian",
    "hu": "Hungarian",
    "hy": "Armenian",
    "id": "Indonesian",
    "is": "Icelandic",
    "it": "Italian",
    "ja": "Japanese",
    "ka": "Georgian",
    "kk": "Kazakh",
    "km": "Khmer",
    "ko": "Korean",
    "lb": "Luxembourgish",
    "lo": "Lao",
    "lt": "Lithuanian",
    "lv": "Latvian",
    "mk": "Macedonian",
    "ml": "Malayalam",
    "mn": "Mongolian",
    "ms": "Malay",
    "mt": "Maltese",
    "my": "Burmese",
    "ne": "Nepali",
    "nl": "Dutch",
    "no": "Norwegian",
    "pl": "Polish",
    "ps": "Pashto",
    "pt": "Portuguese",
    "ro": "Romanian",
    "ru": "Russian",
    "si": "Sinhala",
    "sk": "Slovak",
    "sl": "Slovenian",
    "so": "Somali",
    "sq": "Albanian",
    "sr": "Serbian",
    "sv": "Swedish",
    "sw": "Swahili",
    "ta": "Tamil",
    "te": "Telugu",
    "th": "Thai",
    "tl": "Filipino",
    "tr": "Turkish",
    "uk": "Ukrainian",
    "ur": "Urdu",
    "vi": "Vietnamese",
    "yo": "Yoruba",
    "zh": "Chinese",
}


def detect_dominant_language(json_path: str) -> Tuple[Optional[str], float]:
    """Detect the dominant spoken language from a diarized JSON transcript.

    Each segment in the transcript carries a ``meta.language`` field (an
    ISO-639-1 code set by Whisper) and ``meta.language_probability``.
    The function accumulates segment durations per language code and returns
    the language that accounts for the largest share of total audio time.

    Returns:
        (language_name, proportion) where *language_name* is the full English
        name (e.g. ``"Indonesian"``) or the raw ISO code when the code is not
        in ``WHISPER_LANGUAGE_NAMES``, and *proportion* is a float in [0, 1].
        Returns ``(None, 0.0)`` when the file cannot be read or contains no
        language metadata.
    """
    try:
        data: List[Dict[str, Any]] = json.loads(
            Path(json_path).read_text(encoding="utf-8")
        )
    except (OSError, ValueError):
        return None, 0.0

    durations: Dict[str, float] = {}
    for seg in data:
        lang_code = seg.get("meta", {}).get("language")
        if not lang_code:
            continue
        duration = max(0.0, float(seg.get("end", 0)) - float(seg.get("start", 0)))
        durations[lang_code] = durations.get(lang_code, 0.0) + duration

    total = sum(durations.values())
    if total == 0.0 or not durations:
        return None, 0.0

    dominant_code = max(durations, key=lambda k: durations[k])
    proportion = durations[dominant_code] / total
    language_name = WHISPER_LANGUAGE_NAMES.get(dominant_code, dominant_code)
    return language_name, proportion


if __name__ == "__main__":
    audio_path = "output/tester.wav"  # test input
    result = transcribe_audio_to_text(audio_path)

    wav_path = Path(audio_path)
    txt_path = wav_path.with_suffix(".txt")
    txt_path.write_text(result, encoding="utf-8")

    print(f"\nSaved transcription to: {txt_path}")