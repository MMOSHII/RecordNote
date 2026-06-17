import json
import os
import argparse
from typing import Any, Dict, List

from app.prompts.transcription.prompt_builder import TranscriptionPromptBuilder
from app.utils.summarize_conv import make_provider, LLMProvider

# ── Default runtime settings ──────────────────────────────────────────────────
# The provider and model can be overridden via CLI flags or environment variables.
DEFAULT_PROVIDER = os.getenv("FIX_TRANSCRIBE_PROVIDER", "ollama")
DEFAULT_MODEL = os.getenv("FIX_TRANSCRIBE_MODEL", "llama3.1:8B")
INPUT_FILE = "output/tester.json"
OUTPUT_FILE = "output/tester-corrected.json"

PREV_CONTEXT = 2
NEXT_CONTEXT = 1

_transcription_prompt_builder = TranscriptionPromptBuilder()


def ask_llm(llm: LLMProvider, payload: Dict[str, Any]) -> Dict[str, Any] | None:
    prompt = _transcription_prompt_builder.build_correction_prompt(
        input_json=json.dumps(payload, ensure_ascii=False, indent=2),
        token_budget=2048,
    )
    response_text = llm.ask(prompt)
    return _extract_json_object(response_text)


def _extract_json_object(text: str) -> Dict[str, Any] | None:
    text = text.strip()
    if not text:
        return None
    try:
        obj = json.loads(text)
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        pass

    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        try:
            obj = json.loads(text[start:end + 1])
            return obj if isinstance(obj, dict) else None
        except json.JSONDecodeError:
            return None
    return None


def _build_memory(transcript: List[Dict[str, Any]]) -> Dict[str, List[str]]:
    speakers = sorted(
        {str(seg.get("speaker")) for seg in transcript if seg.get("speaker") is not None}
    )
    languages = sorted(
        {
            str(seg.get("meta", {}).get("language"))
            for seg in transcript
            if seg.get("meta", {}).get("language")
        }
    )
    return {
        "speakers": speakers,
        "names": [],
        "companies": [],
        "products": [],
        "technical_terms": [],
        "project_names": [],
        "languages": languages,
        "recurring_phrases": [],
    }


def _build_segment_payload(
    transcript: List[Dict[str, Any]], index: int, memory: Dict[str, List[str]]
) -> Dict[str, Any]:
    seg = transcript[index]
    start_idx = max(0, index - PREV_CONTEXT)
    end_idx = min(len(transcript), index + NEXT_CONTEXT + 1)

    previous_segments: List[Dict[str, Any]] = []
    next_segments: List[Dict[str, Any]] = []
    for i in range(start_idx, end_idx):
        if i == index:
            continue
        context_seg = {
            "speaker": transcript[i].get("speaker"),
            "text": transcript[i].get("text", ""),
            "start_time": transcript[i].get("start"),
            "end_time": transcript[i].get("end"),
        }
        if i < index:
            previous_segments.append(context_seg)
        else:
            next_segments.append(context_seg)

    confidence = seg.get("meta", {}).get("language_probability")
    payload: Dict[str, Any] = {
        "transcript_segment": seg.get("text", ""),
        "speaker_id": seg.get("speaker"),
        "start_time": seg.get("start"),
        "end_time": seg.get("end"),
        "previous_segments": previous_segments,
        "next_segments": next_segments,
        "memory": memory,
    }
    if confidence is not None:
        payload["confidence"] = confidence
    return payload


def _pick_corrected_text(result: Dict[str, Any] | None, original: str) -> str:
    if not result:
        return original
    value = result.get("corrected_text")
    if isinstance(value, str) and value.strip():
        return value.strip()
    return original


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Context-aware transcript correction — multi-provider LLM"
    )
    parser.add_argument("--input", "-i", default=INPUT_FILE, help="Input JSON transcript")
    parser.add_argument("--output", "-o", default=OUTPUT_FILE, help="Output JSON path")
    parser.add_argument(
        "--provider",
        "-p",
        default=DEFAULT_PROVIDER,
        help=(
            "LLM provider to use for correction. "
            "Examples: ollama, llama_cpp, openai. "
            f"(default: {DEFAULT_PROVIDER})"
        ),
    )
    parser.add_argument(
        "--model",
        "-m",
        default=DEFAULT_MODEL,
        help=(
            "Model name or path. For ollama: model tag (e.g. llama3.1:8B). "
            "For llama_cpp: path to a .gguf file "
            "(can also be set via LLAMA_CPP_MODEL_PATH). "
            f"(default: {DEFAULT_MODEL})"
        ),
    )
    parser.add_argument("--api-key", "-k", default=None, help="API key (or use env var)")
    args = parser.parse_args()

    llm = make_provider(args.provider, model=args.model, api_key=args.api_key)

    with open(args.input, "r", encoding="utf-8") as f:
        transcript: List[Dict[str, Any]] = json.load(f)

    corrected: List[Dict[str, Any]] = []
    memory = _build_memory(transcript)

    print(
        f"Starting context-aware transcript correction "
        f"(provider={args.provider}, model={args.model})..."
    )
    for i, seg in enumerate(transcript):
        original_text = seg.get("text", "")
        payload = _build_segment_payload(transcript, i, memory)
        result = ask_llm(llm, payload)
        new_text = _pick_corrected_text(result, original_text)

        seg["text"] = new_text
        if "whisper" in seg and isinstance(seg["whisper"], list):
            for wseg in seg["whisper"]:
                if "text" in wseg:
                    wseg["text"] = new_text

        corrected.append(seg)

        print(f"Speaker  : {seg.get('speaker')}")
        print(f"Original : {original_text}")
        print(f"Corrected: {new_text}")
        print("-" * 40)

    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(corrected, f, indent=4, ensure_ascii=False)

    print(f"Correction complete. Saved to {args.output}")
