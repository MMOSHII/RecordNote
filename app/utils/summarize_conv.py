import argparse
import json
import logging
import os
import re
from abc import ABC, abstractmethod
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from app.core.llm_errors import normalize_provider_exception
from app.prompts.summary.prompt_builder import SummaryPromptBuilder
from app.services.prompt_safety_service import PromptSafetyService


# =============================
# LLM Provider Abstraction
# =============================
class LLMProvider(ABC):
    """Base class for all LLM providers."""

    @abstractmethod
    def ask(self, prompt: str) -> str:
        ...


class OllamaProvider(LLMProvider):
    def __init__(self, model: str = "qwen3:8b"):
        import ollama

        self.ollama = ollama
        self.model = model
        self._provider_name = "ollama"
        self._model_name = model
        self._ensure_model()

    def _ensure_model(self):
        try:
            installed = [m["model"] for m in self.ollama.list()["models"]]
            if self.model not in installed:
                print(f"Downloading {self.model} ...")
                for p in self.ollama.pull(self.model, stream=True):
                    if "status" in p:
                        print(p["status"])
        except Exception as e:
            print("Model check failed:", e)
            raise

    def ask(self, prompt: str) -> str:
        try:
            r = self.ollama.chat(
                model=self.model,
                messages=[{"role": "user", "content": prompt}],
            )
            return r["message"]["content"]
        except Exception as exc:
            raise normalize_provider_exception(self._provider_name, self._model_name, exc) from exc


class OpenAIProvider(LLMProvider):
    """Works with ChatGPT / OpenAI compatible APIs."""

    def __init__(self, model: str = "gpt-4o-mini", api_key: str | None = None):
        from openai import OpenAI

        self.client = OpenAI(api_key=api_key or os.getenv("OPENAI_API_KEY"))
        self.model = model
        self._provider_name = "openai"
        self._model_name = model

    def ask(self, prompt: str) -> str:
        try:
            r = self.client.chat.completions.create(
                model=self.model,
                messages=[{"role": "user", "content": prompt}],
            )
            return r.choices[0].message.content
        except Exception as exc:
            raise normalize_provider_exception(self._provider_name, self._model_name, exc) from exc


class ClaudeProvider(LLMProvider):
    def __init__(self, model: str = "claude-sonnet-4-20250514", api_key: str | None = None):
        import anthropic

        self.client = anthropic.Anthropic(
            api_key=api_key or os.getenv("ANTHROPIC_API_KEY")
        )
        self.model = model
        self._provider_name = "claude"
        self._model_name = model

    def ask(self, prompt: str) -> str:
        try:
            r = self.client.messages.create(
                model=self.model,
                max_tokens=2048,
                messages=[{"role": "user", "content": prompt}],
            )
            return r.content[0].text
        except Exception as exc:
            raise normalize_provider_exception(self._provider_name, self._model_name, exc) from exc


class GeminiProvider(LLMProvider):
    def __init__(self, model: str = "gemini-2.0-flash", api_key: str | None = None):
        import google.generativeai as genai

        self._provider_name = "gemini"
        self._model_name = model
        genai.configure(api_key=api_key or os.getenv("GOOGLE_API_KEY"))
        self.model = genai.GenerativeModel(model)

    def ask(self, prompt: str) -> str:
        try:
            r = self.model.generate_content(prompt)
            return r.text
        except Exception as exc:
            raise normalize_provider_exception(self._provider_name, self._model_name, exc) from exc


class GroqProvider(LLMProvider):
    """Groq cloud — fast inference for open-source models."""

    def __init__(self, model: str = "llama-3.3-70b-versatile", api_key: str | None = None):
        from groq import Groq

        self.client = Groq(api_key=api_key or os.getenv("GROQ_API_KEY"))
        self.model = model
        self._provider_name = "groq"
        self._model_name = model

    def ask(self, prompt: str) -> str:
        try:
            r = self.client.chat.completions.create(
                model=self.model,
                messages=[{"role": "user", "content": prompt}],
            )
            return r.choices[0].message.content
        except Exception as exc:
            raise normalize_provider_exception(self._provider_name, self._model_name, exc) from exc


class LlamaCppProvider(LLMProvider):
    """
    Local inference via llama-cpp-python (GGUF models).

    The model path is resolved in this order:
      1. The ``model`` argument passed to the constructor.
      2. The ``LLAMA_CPP_MODEL_PATH`` environment variable.

    Additional tuning parameters are read from environment variables:
      LLAMA_CPP_N_CTX         – context window size      (default: 4096)
      LLAMA_CPP_N_GPU_LAYERS  – layers offloaded to GPU  (default: 0 = CPU only)
      LLAMA_CPP_N_THREADS     – CPU threads to use       (default: auto)
      LLAMA_CPP_CHAT_FORMAT   – chat template override   (default: auto-detect)

    Example .env configuration::

        LLAMA_CPP_MODEL_PATH=/models/qwen2.5-7b-instruct-q4_k_m.gguf
        LLAMA_CPP_N_CTX=8192
        LLAMA_CPP_N_GPU_LAYERS=35
    """

    def __init__(self, model: str = "", **kwargs):
        from llama_cpp import Llama

        model_path = model or os.getenv("LLAMA_CPP_MODEL_PATH", "")
        if not model_path:
            raise ValueError(
                "LlamaCppProvider requires a model path. "
                "Pass model='path/to/model.gguf' or set LLAMA_CPP_MODEL_PATH."
            )

        n_ctx = int(os.getenv("LLAMA_CPP_N_CTX", "4096"))
        n_gpu_layers = int(os.getenv("LLAMA_CPP_N_GPU_LAYERS", "0"))
        raw_threads = os.getenv("LLAMA_CPP_N_THREADS", "0")
        n_threads = int(raw_threads) if int(raw_threads) > 0 else None
        chat_format = os.getenv("LLAMA_CPP_CHAT_FORMAT") or None

        self._llm = Llama(
            model_path=model_path,
            n_ctx=n_ctx,
            n_gpu_layers=n_gpu_layers,
            **({"n_threads": n_threads} if n_threads else {}),
            **({"chat_format": chat_format} if chat_format else {}),
            verbose=False,
        )
        self._provider_name = "llama_cpp"
        self._model_name = model_path

    def ask(self, prompt: str) -> str:
        try:
            output = self._llm.create_chat_completion(
                messages=[{"role": "user", "content": prompt}]
            )
            return output["choices"][0]["message"]["content"]
        except Exception as exc:
            raise normalize_provider_exception(self._provider_name, self._model_name, exc) from exc


# Provider registry — add new providers here
PROVIDERS: dict[str, type[LLMProvider]] = {
    "ollama": OllamaProvider,
    "openai": OpenAIProvider,
    "chatgpt": OpenAIProvider,  # alias
    "claude": ClaudeProvider,
    "gemini": GeminiProvider,
    "groq": GroqProvider,
    "llama_cpp": LlamaCppProvider,
    "llamacpp": LlamaCppProvider,  # alias
}


def make_provider(name: str, model: str | None = None, api_key: str | None = None) -> LLMProvider:
    """Factory: instantiate a provider by name with optional overrides.

    Global environment variable overrides (take precedence over per-call arguments):

    ``LLM_PROVIDER``
        Name of the backend to use for **all** LLM calls.  When set, the
        ``name`` argument is ignored and every feature (summarize, chat,
        flashcards, transcript correction) routes through this provider.
        Accepted values are the same as the ``provider`` request field:
        ``ollama``, ``openai`` / ``chatgpt``, ``claude``, ``gemini``,
        ``groq``, ``llama_cpp`` / ``llamacpp``.

    ``LLM_MODEL``
        Default model to use with the active provider.  Overrides the
        ``model`` argument when set.

    ``LLM_API_KEY``
        API key to pass to the active provider.  Overrides the ``api_key``
        argument when set.

    Example – route every LLM call through Gemini::

        LLM_PROVIDER=gemini
        LLM_MODEL=gemini-2.0-flash
        LLM_API_KEY=<your-google-api-key>
    """
    # ── Global overrides ────────────────────────────────────────────────────
    global_provider = os.getenv("LLM_PROVIDER", "").strip()
    if global_provider:
        name = global_provider

    global_model = os.getenv("LLM_MODEL", "").strip()
    if global_model:
        model = global_model

    global_api_key = os.getenv("LLM_API_KEY", "").strip()
    if global_api_key:
        api_key = global_api_key

    # ── Resolve provider class ───────────────────────────────────────────────
    cls = PROVIDERS.get(name.lower())
    if cls is None:
        raise ValueError(
            f"Unknown provider '{name}'. Choose from: {', '.join(PROVIDERS)}"
        )
    kwargs: dict = {}
    if model:
        kwargs["model"] = model
    if api_key:
        kwargs["api_key"] = api_key
    return cls(**kwargs)


# =============================
# Text utilities
# =============================
def load_transcript(path: str) -> str:
    return Path(path).read_text(encoding="utf-8")


def chunk_text(text: str, size: int = 1500, overlap: int = 100) -> list[str]:
    chunks, start = [], 0
    while start < len(text):
        chunks.append(text[start : start + size])
        start += size - overlap
    return chunks


_logger = logging.getLogger(__name__)
_summary_prompt_builder = SummaryPromptBuilder()
_prompt_safety = PromptSafetyService()


# =============================
# Pipeline
# =============================
def summarize_chunk(llm: LLMProvider, chunk: str, idx: int, language: str = "Indonesian") -> str: 
    _logger.info("Summarizing chunk", extra={"event": "summary_chunk_start", "chunk_index": idx})
    safe_chunk = _prompt_safety.boundary_wrap_untrusted(
        _prompt_safety.sanitize_untrusted_text(chunk, source="summary_chunk"),
        label="UNTRUSTED_TRANSCRIPT_CHUNK",
    )
    prompt = _summary_prompt_builder.build_chunk_prompt(
        chunk=safe_chunk,
        language=language,
        token_budget=max(256, int(os.getenv("SUMMARY_CHUNK_PROMPT_TOKEN_BUDGET", "2048"))),
    )
    return llm.ask(prompt)

def _summary_worker_count(llm: LLMProvider) -> int:
    configured = max(1, int(os.getenv("SUMMARY_MAX_WORKERS", "2")))
    if os.getenv("OLLAMA_LIGHTWEIGHT_MODE", "").strip().lower() in {"1", "true", "yes", "on"}:
        return 1
    if isinstance(llm, LlamaCppProvider):
        return 1
    return configured


def summarize_pipeline(llm: LLMProvider, text: str, language: str = "Indonesian"):
    chunks = chunk_text(text)
    _logger.info("Summary pipeline started", extra={"event": "summary_pipeline_start", "chunks": len(chunks)})

    summaries: list[str] = [""] * len(chunks)
    workers = min(len(chunks) or 1, _summary_worker_count(llm))
    if workers <= 1 or len(chunks) <= 1:
        for i, chunk in enumerate(chunks):
            summaries[i] = summarize_chunk(llm, chunk, i + 1, language)
    else:
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="summary-worker") as pool:
            future_to_index = {
                pool.submit(summarize_chunk, llm, chunk, i + 1, language): i for i, chunk in enumerate(chunks)
            }
            for future in as_completed(future_to_index):
                index = future_to_index[future]
                summaries[index] = future.result()

    combined = "\n\n".join(summaries)
    _logger.info("Generating final summary", extra={"event": "summary_final_start"})
    final_prompt = _summary_prompt_builder.build_final_prompt(
        combined=_prompt_safety.boundary_wrap_untrusted(
            _prompt_safety.sanitize_untrusted_text(combined, source="summary_combined"),
            label="UNTRUSTED_SECTION_SUMMARIES",
        ),
        language=language,
        token_budget=max(512, int(os.getenv("SUMMARY_FINAL_PROMPT_TOKEN_BUDGET", "3072"))),
    )
    final_raw = llm.ask(final_prompt)

    # Try to extract JSON block from the response
    json_summary = _extract_json(final_raw)

    return summaries, final_raw, json_summary

def _extract_json(text: str) -> dict: 
    """Extract the first JSON object found in text.""" 
    # Look for json ...  fenced block first import re
    m = re.search(r"```json\s*(\{.*?\})\s*```", text, re.S)
    if m:
        try:
            return json.loads(m.group(1))
        except json.JSONDecodeError:
            pass

    # Fallback: find first { … }
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1:
        try:
            return json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            pass
    return {"raw_output": text}


# =============================
# Save
# =============================
def save_results(base: str, file_path, chunks, final_summary, json_summary): 
    out = Path(file_path).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    safe_base = "".join(c if (c.isalnum() or c in "-_") else "_" for c in str(base)).strip("_") or "summary"
    safe_base = Path(safe_base).name
    (out / f"{safe_base}_chunk_summary.txt").write_text(
        "\n\n".join(chunks), encoding="utf-8"
    )
    (out / f"{safe_base}_final_summary.txt").write_text(final_summary, encoding="utf-8")
    (out / f"{safe_base}_summary.json").write_text(
        json.dumps(json_summary, indent=2, ensure_ascii=False), encoding="utf-8"
    )



if __name__=="__main__": 
    # =============================
    # CLI
    # =============================
    # def main(): 
    parser = argparse.ArgumentParser( description="Conversation Summariser — multi-provider LLM" ) 
    parser.add_argument("file", help="Transcript file (.txt)") 
    parser.add_argument( "--provider", "-p", default="ollama", choices=list(PROVIDERS), help="LLM provider (default: ollama)", ) 
    parser.add_argument("--model", "-m", default=None, help="Override default model") 
    parser.add_argument("--api-key", "-k", default=None, help="API key (or use env var)") 
    parser.add_argument("--save", action="store_true", help="Save results to output/")

    args = parser.parse_args()

    llm = make_provider(args.provider, model=args.model, api_key=args.api_key)
    transcript = load_transcript(args.file)
    chunk_summaries, final_summary, json_summary = summarize_pipeline(llm, transcript)

    print("\n===== RINGKASAN FINAL =====\n")
    print(final_summary)

    if args.save:
        save_results(Path(args.file).stem, chunk_summaries, final_summary, json_summary)
    
    # main()
