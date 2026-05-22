import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.prompts.flashcards.prompt_builder import FlashcardPromptBuilder
from app.utils.summarize_conv import LLMProvider


# =============================
# Timestamp helpers
# =============================

def format_timestamp(seconds: float) -> str:
    """Convert a float number of seconds to HH:MM:SS string."""
    seconds = max(0.0, float(seconds))
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


# =============================
# Transcript context builder
# =============================

def build_timestamped_context(json_path: str) -> str:
    """
    Load a diarized JSON transcript and return a human-readable string where
    every speaker turn is formatted as:

        [HH:MM:SS → HH:MM:SS] Speaker N: <text>

    This context is shared by both the flashcard generator and the chatbot.
    """
    data: List[Dict[str, Any]] = json.loads(
        Path(json_path).read_text(encoding="utf-8")
    )

    lines: List[str] = []
    for entry in data:
        start = format_timestamp(entry.get("start", 0))
        end = format_timestamp(entry.get("end", 0))
        speaker = entry.get("speaker", "?")
        text = entry.get("text", "").strip()
        if text:
            lines.append(f"[{start} → {end}] Speaker {speaker}: {text}")

    return "\n".join(lines)


_flashcard_prompt_builder = FlashcardPromptBuilder()


# =============================
# Generator
# =============================

def generate_flashcards(
    llm: LLMProvider,
    context: str,
    count: int = 10,
    language: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Ask the LLM to generate *count* flashcards from *context*.
    All flashcard content will be written in *language* (e.g. ``"Indonesian"``).
    When *language* is ``None``, the model infers it from the transcript.
    Returns a list of dicts with keys: front, back, type, timestamp.
    Falls back to wrapping the raw response if JSON parsing fails.
    """
    effective_language = language or "the same language as the transcript"
    prompt = _flashcard_prompt_builder.build(
        context=context,
        count=count,
        language=effective_language,
        token_budget=3072,
    )
    raw = llm.ask(prompt)

    # Try fenced ```json … ``` block first
    m = re.search(r"```json\s*(\[.*?\])\s*```", raw, re.S)
    if m:
        try:
            return json.loads(m.group(1))
        except json.JSONDecodeError:
            pass

    # Fallback: first [ … ] in the response
    start = raw.find("[")
    end = raw.rfind("]")
    if start != -1 and end != -1:
        try:
            return json.loads(raw[start : end + 1])
        except json.JSONDecodeError:
            pass

    # Last resort: return the raw text wrapped so callers always get a list
    return [{"front": "Raw LLM output", "back": raw, "type": "qa", "timestamp": "00:00:00"}]
