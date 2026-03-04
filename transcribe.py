from faster_whisper import WhisperModel
from huggingface_hub import snapshot_download

import os
import queue
import sounddevice as sd
import numpy as np



MODEL_DIR = "models/faster-whisper-small"
REPO_ID = "Systran/faster-whisper-small"

SAMPLE_RATE = 16000
CHUNK_DURATION = 5  # seconds per chunk

audio_queue = queue.Queue()

def audio_callback(indata, frames, time, status):
    if status:
        print(status)
    audio_queue.put(indata.copy())


def ensure_model():
    if not os.path.exists(MODEL_DIR) or not os.listdir(MODEL_DIR):
        print("Model not found locally. Downloading...")
        
        snapshot_download(
            repo_id=REPO_ID,
            local_dir=MODEL_DIR,
            local_dir_use_symlinks=False
        )

        print("Model downloaded successfully.")


def transcribe_audio(file_path, lang:str = "id"):
    model = WhisperModel(
        MODEL_DIR,
        device="cpu",
        compute_type="int8"  # low memory usage
    )

    segments, info = model.transcribe(
        file_path,
        language=lang
    )

    print("Detected language:", info.language)
    print("\nTranscription:\n")

    full_text = ""
    for segment in segments:
        text = segment.text.strip()
        full_text += f"[{segment.start:.2f}s -> {segment.end:.2f}s] {text}"

    return full_text.strip()


def realtime_transcribe():
    model = WhisperModel(
        MODEL_DIR,
        device="cpu",
        compute_type="int8"
    )

    print("Listening... Press Ctrl+C to stop.\n")

    with sd.InputStream(
        samplerate=SAMPLE_RATE,
        channels=1,
        callback=audio_callback
    ):
        buffer = np.empty((0, 1), dtype=np.float32)

        while True:
            chunk = audio_queue.get()
            buffer = np.concatenate((buffer, chunk))

            if len(buffer) >= SAMPLE_RATE * CHUNK_DURATION:
                audio_data = buffer[:SAMPLE_RATE * CHUNK_DURATION]
                buffer = buffer[SAMPLE_RATE * CHUNK_DURATION:]

                segments, _ = model.transcribe(
                    audio_data.flatten(),
                    language="id"
                )

                for segment in segments:
                    print(segment.text.strip())


if __name__ == "__main__":
    ensure_model()

    audio_path = "tester.wav" # Test input Wav
    result = transcribe_audio(audio_path)

    print("\nFinal Result:")
    print(result)

    # realtime_transcribe()