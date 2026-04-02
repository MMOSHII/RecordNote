from faster_whisper import WhisperModel
from huggingface_hub import snapshot_download

import os
import numpy as np
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# ──────────────────────────────────────────────
# Configuration
# ──────────────────────────────────────────────

# Use "base" for speed, "small" for better accuracy, "medium" if you have ≥16 GB RAM.
MODEL_SIZE = "large-v3"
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


# ──────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────

def _write_temp_wav(wav: np.ndarray, sr: int) -> str:
    """
    faster-whisper accepts a file path. We write a temp WAV for each diarized segment.
    """
    # Lazy import so transcribe.py can still be imported without soundfile at import-time
    import soundfile as sf

    fd, path = tempfile.mkstemp(suffix=".wav", prefix="seg_")
    os.close(fd)
    sf.write(path, wav.astype(np.float32), sr)
    return path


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
    """
    model = get_model()

    tmp_path = _write_temp_wav(wav, sr)
    try:
        segments, info = model.transcribe(
            tmp_path,
            language=lang,
            beam_size=1,
            vad_filter=True,
            vad_parameters=dict(min_silence_duration_ms=500),
            condition_on_previous_text=False,
            initial_prompt=prompt,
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
    finally:
        try:
            os.remove(tmp_path)
        except OSError:
            pass


if __name__ == "__main__":
    audio_path = "output/tester.wav"  # test input
    result = transcribe_audio_to_text(audio_path)

    wav_path = Path(audio_path)
    txt_path = wav_path.with_suffix(".txt")
    txt_path.write_text(result, encoding="utf-8")

    print(f"\nSaved transcription to: {txt_path}")