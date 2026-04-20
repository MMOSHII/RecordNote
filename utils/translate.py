import json
import re
from pathlib import Path
from typing import Any, Dict, List, Tuple


_SPEAKER_PREFIX = re.compile(r"^(Speaker\s+[^:]+:)(.*)$", re.IGNORECASE)


def _extract_json_array(text: str) -> List[str]:
    text = text.strip()
    if not text:
        return []
    try:
        data = json.loads(text)
        if isinstance(data, list):
            return [str(v) for v in data]
    except json.JSONDecodeError:
        pass

    fence = re.search(r"```json\s*(\[[\s\S]*\])\s*```", text)
    if fence:
        try:
            data = json.loads(fence.group(1))
            if isinstance(data, list):
                return [str(v) for v in data]
        except json.JSONDecodeError:
            pass

    start = text.find("[")
    end = text.rfind("]")
    if start != -1 and end != -1 and end > start:
        try:
            data = json.loads(text[start : end + 1])
            if isinstance(data, list):
                return [str(v) for v in data]
        except json.JSONDecodeError:
            pass
    return []


def _translate_batch(
    llm: Any, texts: List[str], source_language: str, target_language: str
) -> List[str]:
    if not texts:
        return []
    prompt = (
        "Translate each string from "
        f"{source_language} to {target_language}.\n"
        "Rules:\n"
        "1) Keep meaning accurate and natural.\n"
        "2) Keep line-level punctuation and tone.\n"
        "3) Do not add explanations.\n"
        "4) Return ONLY a JSON array of translated strings with exact same length/order.\n\n"
        f"Input JSON array:\n{json.dumps(texts, ensure_ascii=False)}"
    )
    response = llm.ask(prompt)
    translated = _extract_json_array(response or "")
    if len(translated) != len(texts):
        return texts
    return translated


def translate_plain_text_file(
    input_path: str | Path,
    output_path: str | Path,
    llm: Any,
    source_language: str,
    target_language: str,
    *,
    batch_size: int = 24,
) -> None:
    in_path = Path(input_path)
    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    lines = in_path.read_text(encoding="utf-8").splitlines(keepends=True)
    items: List[Tuple[int, str, str, str]] = []
    for i, line in enumerate(lines):
        nl = "\n" if line.endswith("\n") else ""
        body = line[:-1] if nl else line
        leading = body[: len(body) - len(body.lstrip())]
        trailing = body[len(body.rstrip()) :]
        core = body.strip()
        if not core:
            continue
        prefix = ""
        content = core
        m = _SPEAKER_PREFIX.match(core)
        if m:
            prefix = m.group(1)
            content = m.group(2).lstrip()
        if content:
            items.append((i, leading, prefix, trailing + nl))

    contents: List[str] = []
    for i, line in enumerate(lines):
        body = line[:-1] if line.endswith("\n") else line
        core = body.strip()
        if not core:
            continue
        m = _SPEAKER_PREFIX.match(core)
        contents.append(m.group(2).lstrip() if m else core)

    translated_contents: List[str] = []
    for i in range(0, len(contents), batch_size):
        chunk = contents[i : i + batch_size]
        translated_contents.extend(
            _translate_batch(llm, chunk, source_language, target_language)
        )

    t_idx = 0
    for line_index, leading, prefix, suffix in items:
        translated_core = translated_contents[t_idx] if t_idx < len(translated_contents) else ""
        t_idx += 1
        if prefix:
            lines[line_index] = f"{leading}{prefix} {translated_core}{suffix}"
        else:
            lines[line_index] = f"{leading}{translated_core}{suffix}"

    out_path.write_text("".join(lines), encoding="utf-8")


def translate_json_transcript(
    input_path: str | Path,
    output_path: str | Path,
    llm: Any,
    source_language: str,
    target_language: str,
    *,
    batch_size: int = 24,
) -> None:
    in_path = Path(input_path)
    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    data: List[Dict[str, Any]] = json.loads(in_path.read_text(encoding="utf-8"))
    refs: List[Tuple[Dict[str, Any], str]] = []
    texts: List[str] = []

    for entry in data:
        text = entry.get("text")
        if isinstance(text, str) and text.strip():
            refs.append((entry, "text"))
            texts.append(text)
        whisper = entry.get("whisper")
        if isinstance(whisper, list):
            for w_seg in whisper:
                if isinstance(w_seg, dict):
                    w_text = w_seg.get("text")
                    if isinstance(w_text, str) and w_text.strip():
                        refs.append((w_seg, "text"))
                        texts.append(w_text)

    translated: List[str] = []
    for i in range(0, len(texts), batch_size):
        chunk = texts[i : i + batch_size]
        translated.extend(_translate_batch(llm, chunk, source_language, target_language))

    for i, (obj, key) in enumerate(refs):
        if i < len(translated):
            obj[key] = translated[i]

    out_path.write_text(
        json.dumps(data, ensure_ascii=False, indent=4),
        encoding="utf-8",
    )
