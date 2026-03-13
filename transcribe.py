from faster_whisper import WhisperModel
from huggingface_hub import snapshot_download

import os
import numpy as np
from pathlib import Path

# ──────────────────────────────────────────────
# Configuration — tuned for mid-range laptops
# ──────────────────────────────────────────────

# Use "base" for speed, "small" for better accuracy, "medium" if you have ≥16 GB RAM.
MODEL_SIZE = "medium"
MODEL_DIR = f"models/faster-whisper-{MODEL_SIZE}"
REPO_ID = f"Systran/faster-whisper-{MODEL_SIZE}"
# MODEL_DIR = f"models/faster-whisper-medium-id"
# REPO_ID = f"cahya/faster-whisper-medium-id"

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


def ensure_model():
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
# Transcription
# ──────────────────────────────────────────────

def transcribe_audio(file_path: str, lang: str = "id") -> str:
    """
    Transcribe *file_path* and return timestamped text.

    Performance knobs (all safe for mid-range CPUs):
      • beam_size=1        → greedy search, ~2-3x faster than beam=5
      • vad_filter=True     → skips silence, big speedup on real audio
      • condition_on_previous_text=False → avoids hallucination loops
    """
    model = get_model()

    segments, info = model.transcribe(
        file_path,
        language=lang,
        beam_size=1,                        # greedy decoding — much faster
        vad_filter=True,                    # skip silent parts automatically
        vad_parameters=dict(
            min_silence_duration_ms=500,    # merge short pauses
        ),
        condition_on_previous_text=False,   # prevents repetition hallucinations
    )

    print(f"Detected language: {info.language}  "
          f"(probability {info.language_probability:.2%})")
    print("\nTranscription:\n")

    lines: list[str] = []
    for segment in segments:
        text = segment.text.strip()
        line = f"[{segment.start:.2f}s → {segment.end:.2f}s] {text}"
        lines.append(line)

    return "\n".join(lines)


# ──────────────────────────────────────────────
# Entry point
# ──────────────────────────────────────────────

if __name__ == "__main__":
    audio_path = "output/Dokter Tirta Ngomongin Duit.wav"  # test input

    result = transcribe_audio(audio_path)

    # Create txt file with same name
    wav_path = Path(audio_path)
    txt_path = wav_path.with_suffix(".txt")

    txt_path.write_text(result, encoding="utf-8")

    print(f"\nSaved transcription to: {txt_path}")