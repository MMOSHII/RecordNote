from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, List


def _is_embedding_dir(path: Path) -> bool:
    return (path / "config.json").exists() and ((path / "tokenizer.json").exists() or (path / "vocab.txt").exists())


def detect_local_models(root: Path) -> Dict[str, List[str]]:
    if not root.exists():
        return {"gguf": [], "faster_whisper": [], "embeddings": []}

    gguf = [str(p) for p in root.rglob("*.gguf") if p.is_file()]

    fw_dirs: list[str] = []
    for candidate in root.rglob("*"):
        if not candidate.is_dir():
            continue
        name = candidate.name.lower()
        if any(token in name for token in ("faster", "whisper", "large-v3", "medium", "small", "tiny")):
            fw_dirs.append(str(candidate))

    embedding_dirs: list[str] = [str(p) for p in root.rglob("*") if p.is_dir() and _is_embedding_dir(p)]

    return {
        "gguf": sorted(set(gguf)),
        "faster_whisper": sorted(set(fw_dirs)),
        "embeddings": sorted(set(embedding_dirs)),
    }


def auto_register_models(*, env_path: Path, discovered: Dict[str, List[str]]) -> dict[str, str]:
    if not env_path.exists():
        return {}

    current = env_path.read_text(encoding="utf-8")
    additions: dict[str, str] = {}

    if "LLAMA_CPP_MODEL_PATH=" not in current and discovered["gguf"]:
        additions["LLAMA_CPP_MODEL_PATH"] = discovered["gguf"][0]

    if "STT_PROVIDER_WHISPER_CPP_MODEL=" not in current and discovered["gguf"]:
        additions["STT_PROVIDER_WHISPER_CPP_MODEL"] = discovered["gguf"][0]

    if "STT_PROVIDER_FASTER_WHISPER_MODEL_DIR=" not in current and discovered["faster_whisper"]:
        additions["STT_PROVIDER_FASTER_WHISPER_MODEL_DIR"] = discovered["faster_whisper"][0]

    if not additions:
        return {}

    lines = ["", "# Auto-detected local models"]
    for key, value in additions.items():
        normalized = os.path.abspath(value)
        lines.append(f"{key}={normalized}")

    with env_path.open("a", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")

    return additions
