"""
Meeting-oriented diarization (variable #speakers) using:
- Simple but stronger VAD (frame-wise energy dB with hangover)
- Resemblyzer embeddings per speech segment
- Agglomerative clustering on cosine distance
- Temporal smoothing + merging

Now also supports:
- Transcription inside each diarized segment using faster-whisper (nested segments).
Outputs: a single JSON with diarization + nested whisper segments.

Notes:
- Overlap speech remains hard without a neural diarization model (pyannote, speechbrain).
"""

from __future__ import annotations

import os
import json
import collections
from dataclasses import dataclass
from typing import Any, Dict, List, Tuple, Optional

import numpy as np
import torch

from resemblyzer import VoiceEncoder, preprocess_wav
from sklearn.cluster import AgglomerativeClustering


# ==========================
# CONFIG
# ==========================
SAMPLE_RATE = 16000

# Frame-level VAD (hangover-based)
VAD_FRAME_MS = 30
VAD_HOP_MS = 10
VAD_DB_THRESHOLD = -35.0
VAD_MIN_SPEECH_SEC = 0.30
VAD_MIN_SILENCE_SEC = 0.25
VAD_PAD_SEC = 0.15

# Embeddings
SUBSEG_SEC = 1.5
SUBSEG_HOP_SEC = 0.75

# Clustering
MAX_SPEAKERS: Optional[int] = None
CLUSTER_DISTANCE_THRESHOLD = 0.35

# Smoothing/merging
SMOOTH_WIN = 7
MERGE_GAP_SEC = 0.30
MIN_SEGMENT_LEN_SEC = 0
# Speakers with less than ~4.17% of total audio speaking time are treated as short participation.
MIN_SPEAKER_DURATION_FRACTION = 1 / 24

# Transcription language (set None to let whisper auto-detect)
TRANSCRIBE_LANG: Optional[str] = None


# ==========================
# DEVICE
# ==========================

device = torch.device("cpu")
encoder = VoiceEncoder(device=device)


# ==========================
# UTIL
# ==========================

def ensure_dir(path: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)

def frame_rms_db(x: np.ndarray) -> float:
    rms = np.sqrt(np.mean(x**2) + 1e-12)
    return 20.0 * np.log10(rms + 1e-12)

def l2_normalize(x: np.ndarray, eps: float = 1e-9) -> np.ndarray:
    return x / (np.linalg.norm(x) + eps)

def majority_vote(labels: List[int]) -> int:
    c = collections.Counter(labels)
    return int(max(c.items(), key=lambda kv: kv[1])[0])

def smooth_labels(seq: List[int], win: int) -> List[int]:
    if not seq or win <= 1:
        return seq
    half = win // 2
    out = []
    for i in range(len(seq)):
        a = max(0, i - half)
        b = min(len(seq), i + half + 1)
        out.append(majority_vote(seq[a:b]))
    return out

def merge_segments(segments: List[Tuple[float, float, int]]) -> List[Tuple[float, float, int]]:
    if not segments:
        return []

    segments = sorted(segments, key=lambda x: (x[0], x[1]))
    merged: List[List[float | int]] = [list(segments[0])]

    for s, e, spk in segments[1:]:
        ls, le, lspk = float(merged[-1][0]), float(merged[-1][1]), int(merged[-1][2])
        if spk == lspk and (s - le) <= MERGE_GAP_SEC:
            merged[-1][1] = max(le, e)
        else:
            merged.append([s, e, spk])

    out = []
    for s, e, spk in merged:
        if (e - s) >= MIN_SEGMENT_LEN_SEC:
            out.append((float(s), float(e), int(spk)))
    return out

def segment_distance(a_start: float, a_end: float, b_start: float, b_end: float) -> float:
    """Return temporal gap between segments [a_start, a_end] and [b_start, b_end]."""
    if a_end < b_start:
        return b_start - a_end
    if b_end < a_start:
        return a_start - b_end
    return 0.0

def filter_short_speaker_participation(
    segments: List[Dict[str, Any]],
    total_audio_sec: float,
    *,
    min_participation_fraction: float = MIN_SPEAKER_DURATION_FRACTION,
) -> List[Dict[str, Any]]:
    """Filter low-participation speakers and reassign their segments to nearest valid speakers."""
    if not segments or total_audio_sec <= 0:
        return segments

    min_speaker_duration_sec = total_audio_sec * min_participation_fraction
    tuples: List[Tuple[float, float, int]] = sorted(
        [
            (float(seg["start"]), float(seg["end"]), int(seg["speaker"]))
            for seg in segments
        ],
        key=lambda x: (x[0], x[1]),
    )

    durations = collections.Counter()
    for s, e, spk in tuples:
        durations[spk] += (e - s)

    valid_speakers = {spk for spk, dur in durations.items() if dur >= min_speaker_duration_sec}
    if not valid_speakers:
        valid_speakers = {max(durations.items(), key=lambda x: x[1])[0]}

    reassigned = list(tuples)
    valid_segments = [
        (j, other_start, other_end, other_speaker)
        for j, (other_start, other_end, other_speaker) in enumerate(reassigned)
        if other_speaker in valid_speakers
    ]
    for i, (s, e, spk) in enumerate(reassigned):
        if spk in valid_speakers:
            continue

        nearest_speaker: Optional[int] = None
        # Start with a worst-case key and minimize by (time distance, index distance).
        best_key = (float("inf"), float("inf"))
        for j, other_start, other_end, other_speaker in valid_segments:
            # Prefer closest segment in time; use index distance as a deterministic tie-breaker.
            key = (segment_distance(s, e, other_start, other_end), abs(i - j))
            if key < best_key:
                best_key = key
                nearest_speaker = other_speaker

        if nearest_speaker is None:
            nearest_speaker = max(valid_speakers, key=lambda x: durations[x])
        reassigned[i] = (s, e, nearest_speaker)

    merged = merge_segments(reassigned)

    # Recompute after merge because segment merges can change per-speaker totals.
    remapped_durations = collections.Counter()
    for s, e, spk in merged:
        remapped_durations[spk] += (e - s)
    speakers_by_duration = [spk for spk, _ in remapped_durations.most_common()]
    remap = {spk: i for i, spk in enumerate(speakers_by_duration)}

    return [{"start": float(s), "end": float(e), "speaker": int(remap[spk])} for s, e, spk in merged]


# ==========================
# VAD
# ==========================

def vad_segments(wav: np.ndarray, sr: int) -> List[Tuple[int, int]]:
    frame = int(sr * VAD_FRAME_MS / 1000.0)
    hop = int(sr * VAD_HOP_MS / 1000.0)

    min_speech = int(VAD_MIN_SPEECH_SEC * sr)
    min_silence = int(VAD_MIN_SILENCE_SEC * sr)
    pad = int(VAD_PAD_SEC * sr)

    voiced = []
    for start in range(0, len(wav) - frame + 1, hop):
        x = wav[start:start + frame]
        voiced.append(frame_rms_db(x) >= VAD_DB_THRESHOLD)

    segments: List[Tuple[int, int]] = []
    in_seg = False
    seg_start = 0
    silence_run = 0

    for i, is_voice in enumerate(voiced):
        t = i * hop
        if is_voice:
            if not in_seg:
                in_seg = True
                seg_start = t
            silence_run = 0
        else:
            if in_seg:
                silence_run += hop
                if silence_run >= min_silence:
                    seg_end = t - silence_run
                    if seg_end - seg_start >= min_speech:
                        s = max(0, seg_start - pad)
                        e = min(len(wav), seg_end + pad)
                        segments.append((s, e))
                    in_seg = False
                    silence_run = 0

    if in_seg:
        seg_end = len(wav)
        if seg_end - seg_start >= min_speech:
            s = max(0, seg_start - pad)
            e = min(len(wav), seg_end + pad)
            segments.append((s, e))

    return segments


# ==========================
# EMBEDDINGS
# ==========================

@dataclass
class SubSegment:
    start_s: float
    end_s: float
    emb: np.ndarray

def embed_subsegments(wav: np.ndarray, sr: int, segs: List[Tuple[int, int]]) -> List[SubSegment]:
    out: List[SubSegment] = []
    win = int(SUBSEG_SEC * sr)
    hop = int(SUBSEG_HOP_SEC * sr)

    for s, e in segs:
        if e - s < int(0.5 * sr):
            continue

        region = wav[s:e]
        if len(region) < win:
            pad = win - len(region)
            region2 = np.pad(region, (0, pad), mode="constant")
            emb = encoder.embed_utterance(region2.astype(np.float32))
            out.append(SubSegment(s / sr, e / sr, l2_normalize(np.asarray(emb))))
            continue

        for rs in range(0, len(region) - win + 1, hop):
            re = rs + win
            chunk = region[rs:re]
            emb = encoder.embed_utterance(chunk.astype(np.float32))
            out.append(SubSegment((s + rs) / sr, (s + re) / sr, l2_normalize(np.asarray(emb))))

    return out


# ==========================
# CLUSTERING
# ==========================

def cluster_embeddings(embs: np.ndarray) -> np.ndarray:
    if MAX_SPEAKERS is None:
        model = AgglomerativeClustering(
            n_clusters=None,
            metric="cosine",
            linkage="average",
            distance_threshold=CLUSTER_DISTANCE_THRESHOLD,
        )
    else:
        model = AgglomerativeClustering(
            n_clusters=MAX_SPEAKERS,
            metric="cosine",
            linkage="average",
        )
    return model.fit_predict(embs)


# ==========================
# DIARIZE + TRANSCRIBE
# ==========================

def diarize(wav: np.ndarray, sr: int) -> List[Dict[str, Any]]:
    # 1) VAD
    speech_segs = vad_segments(wav, sr)
    if not speech_segs:
        return []

    # 2) embeddings
    subs = embed_subsegments(wav, sr, speech_segs)
    if not subs:
        return []

    X = np.stack([s.emb for s in subs], axis=0)

    # 3) cluster
    labels = cluster_embeddings(X).astype(int).tolist()

    # 4) smoothing
    labels_sm = smooth_labels(labels, SMOOTH_WIN)

    # 5) subsegment -> merged segments
    raw_segments: List[Tuple[float, float, int]] = [
        (subs[i].start_s, subs[i].end_s, int(labels_sm[i]))
        for i in range(len(subs))
    ]
    merged = merge_segments(raw_segments)

    # Renumber speakers by talk time
    durations = collections.Counter()
    for s, e, spk in merged:
        durations[spk] += (e - s)
    order = [spk for spk, _ in durations.most_common()]
    remap = {spk: i for i, spk in enumerate(order)}
    merged = [(s, e, remap[spk]) for s, e, spk in merged]

    return [{"start": float(s), "end": float(e), "speaker": int(spk)} for s, e, spk in merged]


def diarize_and_transcribe(audio_path: str, out_json: str, *, lang: Optional[str] = TRANSCRIBE_LANG) -> None:
    from app.utils import transcribe_wav_segment

    ensure_dir(out_json)

    # Full wav (16k mono float) for consistent segmentation
    wav = preprocess_wav(audio_path)
    sr = SAMPLE_RATE

    diar_segments = diarize(wav, sr)
    diar_segments = filter_short_speaker_participation(diar_segments, len(wav) / sr)

    if not diar_segments:
        with open(out_json, "w", encoding="utf-8") as f:
            json.dump([], f, indent=4, ensure_ascii=False)
        print("No speech detected.")
        return

    out: List[Dict[str, Any]] = []
    for seg in diar_segments:
        s = float(seg["start"])
        e = float(seg["end"])
        spk = int(seg["speaker"])

        # slice samples
        s_i = max(0, int(s * sr))
        e_i = min(len(wav), int(e * sr))
        chunk = wav[s_i:e_i]

        # Skip chunks that are too short for reliable transcription.
        # Whisper hallucinates heavily on segments under ~1 second.
        duration_sec = (e_i - s_i) / sr
        if duration_sec < MIN_SEGMENT_LEN_SEC:
            continue

        whisper_segs, info = transcribe_wav_segment(chunk, sr, lang=lang)

        # Skip segments where Whisper produced no confident output.
        if not whisper_segs:
            continue

        # Convert whisper segment times to absolute timeline
        whisper_abs: List[Dict[str, Any]] = []
        for ws in whisper_segs:
            whisper_abs.append(
                {
                    "start": float(ws["start"] + s),
                    "end": float(ws["end"] + s),
                    "text": ws["text"],
                }
            )

        combined_text = " ".join([w["text"] for w in whisper_abs]).strip()
        # Drop the segment if the combined transcription is empty after joining.
        if not combined_text:
            continue

        out.append(
            {
                "start": s,
                "end": e,
                "speaker": spk,
                "whisper": whisper_abs,
                "text": combined_text,
                "meta": {
                    "language": info.get("language"),
                    "language_probability": info.get("language_probability"),
                },
            }
        )

    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=4, ensure_ascii=False)

    print(f"Saved diarization+transcription to {out_json}")
    print(f"Estimated speakers: {len(set([d['speaker'] for d in out]))}")


if __name__ == "__main__":
    AUDIO_PATH = "output/tester.wav"
    OUT_JSON = "output/tester.json"
    diarize_and_transcribe(AUDIO_PATH, OUT_JSON, lang=TRANSCRIBE_LANG)
