"""
Meeting-oriented diarization (variable #speakers) using:
- Simple but stronger VAD (frame-wise energy dB with hangover)
- Resemblyzer embeddings per speech segment
- Agglomerative clustering on cosine distance
- Temporal smoothing + merging
Outputs: output/merged.json

Install deps:
  pip install resemblyzer librosa scikit-learn numpy torch

Notes:
- For best accuracy in real meetings, consider swapping VAD with webrtcvad or pyannote VAD.
- This approach assumes one dominant speaker per segment window; strong overlap speech remains hard without a
  neural diarization model (pyannote, speechbrain).
"""

from __future__ import annotations

import os
import json
import math
import collections
from dataclasses import dataclass
from typing import List, Tuple, Optional

import numpy as np
import torch
import librosa

from resemblyzer import VoiceEncoder, preprocess_wav
from sklearn.cluster import AgglomerativeClustering
from sklearn.metrics.pairwise import cosine_similarity


# ==========================
# CONFIG
# ==========================

AUDIO_PATH = "output/Frieren： Beyond Journey's End - Episode 34 [Takarir Indonesia].wav"
OUT_JSON = "output/Frieren： Beyond Journey's End - Episode 34 [Takarir Indonesia].json"

SAMPLE_RATE = 16000

# Frame-level VAD (hangover-based)
VAD_FRAME_MS = 30                 # 20-30ms typical
VAD_HOP_MS = 10
VAD_DB_THRESHOLD = -35.0          # tune per audio
VAD_MIN_SPEECH_SEC = 0.30         # discard tiny speech blips
VAD_MIN_SILENCE_SEC = 0.25        # required silence to close a segment
VAD_PAD_SEC = 0.15                # pad segments for embeddings

# Embeddings: create subsegments inside each VAD region to help clustering
SUBSEG_SEC = 1.5                  # embedding window
SUBSEG_HOP_SEC = 0.75

# Clustering
# If you know typical max speakers, set it; else leave None.
MAX_SPEAKERS: Optional[int] = None

# Distance threshold for clustering (cosine distance). Smaller -> more clusters.
# Good starting range for meetings: 0.25 - 0.45. Tune.
CLUSTER_DISTANCE_THRESHOLD = 0.35

# Smoothing/merging
SMOOTH_WIN = 7                    # majority vote on neighbor labels (odd number)
MERGE_GAP_SEC = 0.30              # merge same-speaker segments separated by small gaps
MIN_SEGMENT_LEN_SEC = 0.40        # drop tiny final segments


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

    # drop short
    out = []
    for s, e, spk in merged:
        if (e - s) >= MIN_SEGMENT_LEN_SEC:
            out.append((float(s), float(e), int(spk)))
    return out


# ==========================
# VAD (hangover segmentation)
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

    # Convert frame indices to sample indices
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

    # Close last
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
            # Pad short regions to win length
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
    """
    Agglomerative clustering using cosine distance.
    If MAX_SPEAKERS is None, we use distance_threshold to choose #clusters.
    """
    # sklearn uses "metric" in newer versions; but "affinity" exists for older ones.
    # We'll use metric="cosine" and linkage="average".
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
# MAIN
# ==========================

def main() -> None:
    ensure_dir(OUT_JSON)

    # Prefer preprocess_wav on path for consistent normalization/resampling
    wav = preprocess_wav(AUDIO_PATH)  # typically 16k mono float
    sr = SAMPLE_RATE

    # 1) VAD segments
    speech_segs = vad_segments(wav, sr)
    if not speech_segs:
        with open(OUT_JSON, "w", encoding="utf-8") as f:
            json.dump([], f, indent=4)
        print("No speech detected.")
        return

    # 2) embeddings for subsegments
    subs = embed_subsegments(wav, sr, speech_segs)
    if not subs:
        with open(OUT_JSON, "w", encoding="utf-8") as f:
            json.dump([], f, indent=4)
        print("No embeddable speech segments.")
        return

    X = np.stack([s.emb for s in subs], axis=0)

    # 3) cluster
    labels = cluster_embeddings(X).astype(int).tolist()

    # 4) temporal smoothing on subsegment labels
    labels_sm = smooth_labels(labels, SMOOTH_WIN)

    # 5) convert to segments (subsegment boundaries) and merge
    raw_segments: List[Tuple[float, float, int]] = [
        (subs[i].start_s, subs[i].end_s, int(labels_sm[i]))
        for i in range(len(subs))
    ]
    merged = merge_segments(raw_segments)

    # Optional: renumber speakers by total speaking time (speaker_0 = most talkative)
    durations = collections.Counter()
    for s, e, spk in merged:
        durations[spk] += (e - s)
    order = [spk for spk, _ in durations.most_common()]
    remap = {spk: i for i, spk in enumerate(order)}
    merged = [(s, e, remap[spk]) for s, e, spk in merged]

    out = [{"start": float(s), "end": float(e), "speaker": int(spk)} for s, e, spk in merged]
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=4, ensure_ascii=False)

    print(f"Saved diarization to {OUT_JSON}")
    print(f"Estimated speakers: {len(set([d['speaker'] for d in out]))}")
    print("Tip: tune CLUSTER_DISTANCE_THRESHOLD (0.25-0.45) for your meeting recordings.")


if __name__ == "__main__":
    main()