"""
CTranslate2-based multilingual translation using NLLB-200.

Replaces the LLM-based translation backend with an efficient, low-resource
CTranslate2 inference engine.  The default model is NLLB-200 distilled 600M,
which supports 200+ languages via FLORES-200 language codes.

On first use the model is downloaded from Hugging Face Hub and converted to
CTranslate2 int8 format.  Subsequent calls reuse the cached model files.
"""

import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


_SPEAKER_PREFIX = re.compile(r"^(Speaker\s+[^:]+:)(.*)$", re.IGNORECASE)

# ──────────────────────────────────────────────
# Default model configuration
# ──────────────────────────────────────────────

DEFAULT_MODEL_NAME = "facebook/nllb-200-distilled-600M"
DEFAULT_CT2_DIR = "models/nllb-200-distilled-600M-ct2"
DEFAULT_DEVICE = "cpu"
DEFAULT_COMPUTE_TYPE = "int8"

# Batch size used when calling translator.translate_batch().
# Larger values improve throughput; smaller values reduce peak RAM.
CT2_BATCH_SIZE = 32
CT2_BEAM_SIZE = 2
CT2_MAX_DECODING_LENGTH = 512
CT2_MAX_ENCODING_LENGTH = 512

# ──────────────────────────────────────────────
# FLORES-200 language code mapping
# ──────────────────────────────────────────────
# Maps common language names and ISO codes to FLORES-200 codes accepted by NLLB.
# Raw FLORES-200 codes (e.g. "eng_Latn") are accepted directly without a lookup.
FLORES200_CODES: Dict[str, str] = {
    # English
    "english": "eng_Latn", "en": "eng_Latn", "eng": "eng_Latn",
    # Indonesian
    "indonesian": "ind_Latn", "bahasa indonesia": "ind_Latn",
    "id": "ind_Latn", "ind": "ind_Latn",
    # Malay
    "malay": "zsm_Latn", "bahasa melayu": "zsm_Latn", "ms": "zsm_Latn",
    # French
    "french": "fra_Latn", "français": "fra_Latn", "fr": "fra_Latn", "fra": "fra_Latn",
    # German
    "german": "deu_Latn", "deutsch": "deu_Latn", "de": "deu_Latn", "deu": "deu_Latn",
    # Spanish
    "spanish": "spa_Latn", "español": "spa_Latn", "es": "spa_Latn", "spa": "spa_Latn",
    # Portuguese
    "portuguese": "por_Latn", "português": "por_Latn", "pt": "por_Latn", "por": "por_Latn",
    # Italian
    "italian": "ita_Latn", "italiano": "ita_Latn", "it": "ita_Latn", "ita": "ita_Latn",
    # Dutch
    "dutch": "nld_Latn", "nederlands": "nld_Latn", "nl": "nld_Latn", "nld": "nld_Latn",
    # Russian
    "russian": "rus_Cyrl", "русский": "rus_Cyrl", "ru": "rus_Cyrl", "rus": "rus_Cyrl",
    # Arabic
    "arabic": "arb_Arab", "ar": "arb_Arab", "ara": "arb_Arab",
    # Chinese Simplified
    "chinese": "zho_Hans", "chinese simplified": "zho_Hans",
    "zh": "zho_Hans", "zho": "zho_Hans", "mandarin": "zho_Hans",
    # Chinese Traditional
    "chinese traditional": "zho_Hant", "zh-tw": "zho_Hant",
    # Japanese
    "japanese": "jpn_Jpan", "ja": "jpn_Jpan", "jpn": "jpn_Jpan",
    # Korean
    "korean": "kor_Hang", "ko": "kor_Hang", "kor": "kor_Hang",
    # Hindi
    "hindi": "hin_Deva", "hi": "hin_Deva", "hin": "hin_Deva",
    # Thai
    "thai": "tha_Thai", "th": "tha_Thai", "tha": "tha_Thai",
    # Vietnamese
    "vietnamese": "vie_Latn", "tiếng việt": "vie_Latn", "vi": "vie_Latn", "vie": "vie_Latn",
    # Turkish
    "turkish": "tur_Latn", "türkçe": "tur_Latn", "tr": "tur_Latn", "tur": "tur_Latn",
    # Polish
    "polish": "pol_Latn", "polski": "pol_Latn", "pl": "pol_Latn", "pol": "pol_Latn",
    # Ukrainian
    "ukrainian": "ukr_Cyrl", "uk": "ukr_Cyrl", "ukr": "ukr_Cyrl",
    # Swahili
    "swahili": "swh_Latn", "kiswahili": "swh_Latn", "sw": "swh_Latn",
    # Bengali
    "bengali": "ben_Beng", "bangla": "ben_Beng", "bn": "ben_Beng", "ben": "ben_Beng",
    # Tamil
    "tamil": "tam_Taml", "ta": "tam_Taml", "tam": "tam_Taml",
    # Urdu
    "urdu": "urd_Arab", "ur": "urd_Arab", "urd": "urd_Arab",
    # Persian / Farsi
    "persian": "pes_Arab", "farsi": "pes_Arab", "fa": "pes_Arab",
    # Swedish
    "swedish": "swe_Latn", "svenska": "swe_Latn", "sv": "swe_Latn", "swe": "swe_Latn",
    # Danish
    "danish": "dan_Latn", "dansk": "dan_Latn", "da": "dan_Latn", "dan": "dan_Latn",
    # Norwegian
    "norwegian": "nob_Latn", "norsk": "nob_Latn", "no": "nob_Latn", "nob": "nob_Latn",
    # Finnish
    "finnish": "fin_Latn", "suomi": "fin_Latn", "fi": "fin_Latn", "fin": "fin_Latn",
    # Greek
    "greek": "ell_Grek", "ελληνικά": "ell_Grek", "el": "ell_Grek", "ell": "ell_Grek",
    # Czech
    "czech": "ces_Latn", "čeština": "ces_Latn", "cs": "ces_Latn", "ces": "ces_Latn",
    # Romanian
    "romanian": "ron_Latn", "română": "ron_Latn", "ro": "ron_Latn", "ron": "ron_Latn",
    # Hungarian
    "hungarian": "hun_Latn", "magyar": "hun_Latn", "hu": "hun_Latn", "hun": "hun_Latn",
}

_FLORES200_CODE_PATTERN = re.compile(r"^[a-z]{3}_[A-Z][a-z]{3}$")


def resolve_flores200(language: str) -> str:
    """Resolve a language name, ISO code, or FLORES-200 code to its FLORES-200 tag.

    Raises ValueError for unrecognised values.
    """
    stripped = language.strip()
    if _FLORES200_CODE_PATTERN.match(stripped):
        return stripped
    code = FLORES200_CODES.get(stripped.lower())
    if code is not None:
        return code
    raise ValueError(
        f"Unknown language '{language}'. "
        "Provide a language name (e.g. 'English', 'Indonesian') "
        "or a FLORES-200 code (e.g. 'eng_Latn', 'ind_Latn')."
    )


# ──────────────────────────────────────────────
# CTranslate2 translation engine
# ──────────────────────────────────────────────

class CTranslate2Translator:
    """Multilingual translator backed by CTranslate2 and NLLB-200.

    The model is downloaded from Hugging Face Hub and converted to
    CTranslate2 int8 format on first use; subsequent calls reuse the
    cached files.  The HuggingFace ``transformers`` tokenizer is used for
    encoding and decoding so that special language tokens are handled
    correctly.
    """

    def __init__(
        self,
        model_name: str = DEFAULT_MODEL_NAME,
        ct2_dir: str = DEFAULT_CT2_DIR,
        device: str = DEFAULT_DEVICE,
        compute_type: str = DEFAULT_COMPUTE_TYPE,
    ) -> None:
        self._model_name = model_name
        self._ct2_dir = ct2_dir
        self._device = device
        self._compute_type = compute_type
        self._translator: Any = None
        self._tokenizer: Any = None

    # ── private helpers ──────────────────────────────────────────────────

    def _ensure_model(self) -> None:
        """Download and convert the HF model to CTranslate2 format if needed."""
        ct2_model_file = os.path.join(self._ct2_dir, "model.bin")
        if os.path.exists(ct2_model_file):
            return

        os.makedirs(self._ct2_dir, exist_ok=True)
        print(f"[CTranslate2] Converting '{self._model_name}' to CTranslate2 format (int8).")
        print("[CTranslate2] This is a one-time operation; the model will be cached locally.")

        try:
            from ctranslate2.converters import TransformersConverter
        except ImportError as exc:
            raise RuntimeError(
                "ctranslate2>=4.0.0 is required for model conversion. "
                "Install it with: pip install 'ctranslate2>=4.0.0'"
            ) from exc

        converter = TransformersConverter(
            self._model_name,
            low_cpu_mem_usage=True,
        )
        converter.convert(self._ct2_dir, quantization=self._compute_type, force=True)
        print(f"[CTranslate2] Model saved to '{self._ct2_dir}'.")

    def _load(self) -> None:
        """Initialise translator and tokenizer (idempotent)."""
        if self._translator is not None:
            return

        self._ensure_model()

        try:
            import ctranslate2
        except ImportError as exc:
            raise RuntimeError(
                "ctranslate2 is not installed. Install it with: pip install 'ctranslate2>=4.0.0'"
            ) from exc

        try:
            from transformers import AutoTokenizer
        except ImportError as exc:
            raise RuntimeError(
                "transformers is required for tokenization. "
                "Install it with: pip install 'transformers>=4.48.0'"
            ) from exc

        self._translator = ctranslate2.Translator(
            self._ct2_dir,
            device=self._device,
            compute_type=self._compute_type,
            # Use half the logical CPU count for inter-op parallelism to avoid
            # contention with other threads in the server process.
            inter_threads=max(1, (os.cpu_count() or 2) // 2),
        )
        self._tokenizer = AutoTokenizer.from_pretrained(self._model_name)
        print(
            f"[CTranslate2] Translator ready "
            f"(device={self._device}, compute_type={self._compute_type})."
        )

    def _encode(self, texts: List[str], src_code: str) -> List[List[str]]:
        """Tokenize a batch of texts for the given source language."""
        self._tokenizer.src_lang = src_code
        return [
            self._tokenizer.convert_ids_to_tokens(
                self._tokenizer(t, truncation=True, max_length=CT2_MAX_ENCODING_LENGTH)["input_ids"]
            )
            for t in texts
        ]

    def _decode(self, token_lists: List[List[str]]) -> List[str]:
        """Decode a batch of token lists back to strings, skipping special tokens."""
        results = []
        for tokens in token_lists:
            ids = self._tokenizer.convert_tokens_to_ids(tokens)
            results.append(
                self._tokenizer.decode(ids, skip_special_tokens=True)
            )
        return results

    # ── public API ───────────────────────────────────────────────────────

    def translate_batch(
        self,
        texts: List[str],
        source_language: str,
        target_language: str,
        *,
        batch_size: int = CT2_BATCH_SIZE,
    ) -> List[str]:
        """Translate a list of strings from *source_language* to *target_language*.

        Languages may be specified as common names, ISO codes, or FLORES-200
        codes (e.g. ``'Indonesian'``, ``'id'``, ``'ind_Latn'``).

        Returns a list of the same length as *texts*.
        """
        if not texts:
            return []

        src_code = resolve_flores200(source_language)
        tgt_code = resolve_flores200(target_language)

        self._load()

        results: List[str] = []
        for offset in range(0, len(texts), batch_size):
            chunk = texts[offset : offset + batch_size]
            source_tokens = self._encode(chunk, src_code)
            target_prefix = [[tgt_code]] * len(chunk)
            translations = self._translator.translate_batch(
                source_tokens,
                target_prefix=target_prefix,
                beam_size=CT2_BEAM_SIZE,
                max_decoding_length=CT2_MAX_DECODING_LENGTH,
            )
            # Each hypothesis starts with the forced target-language prefix
            # token; drop it before decoding.
            output_tokens = [
                res.hypotheses[0][1:] if res.hypotheses[0] and res.hypotheses[0][0] == tgt_code
                else res.hypotheses[0]
                for res in translations
            ]
            results.extend(self._decode(output_tokens))

        return results


# ──────────────────────────────────────────────
# Singleton cache
# ──────────────────────────────────────────────

_translator_cache: Dict[str, "CTranslate2Translator"] = {}


def get_translator(
    model_name: Optional[str] = None,
    *,
    ct2_dir: Optional[str] = None,
    device: str = DEFAULT_DEVICE,
    compute_type: str = DEFAULT_COMPUTE_TYPE,
) -> CTranslate2Translator:
    """Return a cached :class:`CTranslate2Translator` instance.

    Instances are keyed by ``model_name:device:compute_type`` so repeated
    calls with the same arguments avoid redundant initialisation.
    """
    name = model_name or DEFAULT_MODEL_NAME
    key = f"{name}:{device}:{compute_type}"
    if key not in _translator_cache:
        _translator_cache[key] = CTranslate2Translator(
            model_name=name,
            ct2_dir=ct2_dir or DEFAULT_CT2_DIR,
            device=device,
            compute_type=compute_type,
        )
    return _translator_cache[key]


# ──────────────────────────────────────────────
# File-level translation helpers
# ──────────────────────────────────────────────

def translate_plain_text_file(
    input_path: str | Path,
    output_path: str | Path,
    translator: CTranslate2Translator,
    source_language: str,
    target_language: str,
    *,
    batch_size: int = CT2_BATCH_SIZE,
) -> None:
    """Translate a plain-text transcript file preserving structure.

    Speaker-prefix labels (``Speaker N:``) are kept intact; only the speech
    content following the label is translated.  Empty lines and whitespace
    are preserved verbatim.
    """
    in_path = Path(input_path)
    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    lines = in_path.read_text(encoding="utf-8").splitlines(keepends=True)
    items: List[Tuple[int, str, str, str, str]] = []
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
            items.append((i, leading, prefix, trailing + nl, content))

    if not items:
        out_path.write_text("".join(lines), encoding="utf-8")
        return

    contents = [item[4] for item in items]
    translated_contents = translator.translate_batch(
        contents,
        source_language,
        target_language,
        batch_size=batch_size,
    )

    if len(translated_contents) != len(items):
        raise ValueError(
            f"Incomplete translation result for text file: "
            f"expected {len(items)} translated lines but got {len(translated_contents)}."
        )

    for (line_index, leading, prefix, suffix, _), translated_core in zip(
        items, translated_contents
    ):
        if prefix:
            lines[line_index] = f"{leading}{prefix} {translated_core}{suffix}"
        else:
            lines[line_index] = f"{leading}{translated_core}{suffix}"

    out_path.write_text("".join(lines), encoding="utf-8")


# def translate_json_transcript(
#     input_path: str | Path,
#     output_path: str | Path,
#     translator: CTranslate2Translator,
#     source_language: str,
#     target_language: str,
#     *,
#     batch_size: int = CT2_BATCH_SIZE,
# ) -> None:
#     """Translate a JSON transcript preserving structure, timestamps, and speaker metadata.

#     Both the top-level ``text`` field and nested ``whisper`` segment texts are
#     translated.  All other fields are kept unchanged.
#     """
#     in_path = Path(input_path)
#     out_path = Path(output_path)
#     out_path.parent.mkdir(parents=True, exist_ok=True)

#     data: List[Dict[str, Any]] = json.loads(in_path.read_text(encoding="utf-8"))
#     refs: List[Tuple[Dict[str, Any], str]] = []
#     texts: List[str] = []

#     for entry in data:
#         text = entry.get("text")
#         if isinstance(text, str) and text.strip():
#             refs.append((entry, "text"))
#             texts.append(text)
#         whisper = entry.get("whisper")
#         if isinstance(whisper, list):
#             for w_seg in whisper:
#                 if isinstance(w_seg, dict):
#                     w_text = w_seg.get("text")
#                     if isinstance(w_text, str) and w_text.strip():
#                         refs.append((w_seg, "text"))
#                         texts.append(w_text)

#     if texts:
#         translated = translator.translate_batch(
#             texts,
#             source_language,
#             target_language,
#             batch_size=batch_size,
#         )
#         if len(translated) != len(texts):
#             raise ValueError(
#                 f"Incomplete translation result for JSON transcript: "
#                 f"expected {len(texts)} items but got {len(translated)}."
#             )
#         for (obj, key), translated_text in zip(refs, translated):
#             obj[key] = translated_text

#     out_path.write_text(
#         json.dumps(data, ensure_ascii=False, indent=4),
#         encoding="utf-8",
#     )

def translate_json_transcript(
    input_path: str | Path,
    output_path: str | Path,
    translator: CTranslate2Translator,
    source_language: str,
    target_language: str,
    *,
    batch_size: int = CT2_BATCH_SIZE,
) -> None:
    """Translate a JSON transcript preserving structure, timestamps, and speaker metadata.

    Both the top-level ``text`` field and nested ``whisper`` segment texts are
    translated.  All other fields are kept unchanged.
    """
    in_path = Path(input_path)
    out_path = Path(output_path)

    data: List[Dict[str, Any]] = json.loads(in_path.read_text(encoding="utf-8"))
    src_flores = resolve_flores200(source_language)
    tgt_flores = resolve_flores200(target_language)
    
    tgt_short = target_language.lower()[:2] 

    refs = []
    texts_to_translate = []

    for entry in data:
        meta = entry.get("meta", {})
        current_lang = meta.get("language", "")
        
        is_match = False
        if current_lang:
            try:
                if resolve_flores200(current_lang) == src_flores:
                    is_match = True
            except ValueError:
                pass

        if is_match:
            text = entry.get("text")
            if text:
                refs.append((entry, "text"))
                texts_to_translate.append(text)
            
            whisper = entry.get("whisper", [])
            for segment in whisper:
                w_text = segment.get("text")
                if w_text:
                    refs.append((segment, "text"))
                    texts_to_translate.append(w_text)
            
            meta["language"] = tgt_short

    if texts_to_translate:
        translated_results = translator.translate_batch(
            texts_to_translate,
            source_language=src_flores,
            target_language=tgt_flores,
            batch_size=batch_size,
        )

        for (obj, key), translated_text in zip(refs, translated_results):
            obj[key] = translated_text

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(data, ensure_ascii=False, indent=4),
        encoding="utf-8",
    )

if __name__ == "__main__":
    import argparse
    import sys

    parser = argparse.ArgumentParser(description="Translate plain text or JSON transcripts using CTranslate2 and NLLB-200.")
    parser.add_argument("input", help="Path to the input file (.txt or .json)")
    parser.add_argument("output", help="Path to save the translated file")
    parser.add_argument("--src", required=True, help="Source language (e.g., 'English', 'en', 'eng_Latn')")
    parser.add_argument("--tgt", required=True, help="Target language (e.g., 'French', 'fr', 'fra_Latn')")
    parser.add_argument("--device", default=DEFAULT_DEVICE, help="Device to use (cpu, cuda)")
    parser.add_argument("--compute_type", default=DEFAULT_COMPUTE_TYPE, help="Quantization (int8, float16, etc.)")
    parser.add_argument("--batch_size", type=int, default=CT2_BATCH_SIZE, help="Batch size for translation")

    args = parser.parse_args()

    # Initialize the translator via the singleton cache
    try:
        translator = get_translator(
            device=args.device,
            compute_type=args.compute_type
        )

        input_path = Path(args.input)
        if not input_path.exists():
            print(f"Error: Input file '{args.input}' not found.")
            sys.exit(1)

        # Determine file type and call the appropriate helper
        if input_path.suffix.lower() == ".json":
            print(f"Processing JSON transcript: {input_path.name}")
            translate_json_transcript(
                args.input, args.output, translator, args.src, args.tgt, batch_size=args.batch_size
            )
        else:
            print(f"Processing plain text file: {input_path.name}")
            translate_plain_text_file(
                args.input, args.output, translator, args.src, args.tgt, batch_size=args.batch_size
            )

        print(f"Translation complete. Saved to: {args.output}")

    except Exception as e:
        print(f"An error occurred: {e}")
        sys.exit(1)