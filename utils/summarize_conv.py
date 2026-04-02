import argparse
import json
import os
import re
from abc import ABC, abstractmethod
from pathlib import Path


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
        r = self.ollama.chat(
            model=self.model,
            messages=[{"role": "user", "content": prompt}],
        )
        return r["message"]["content"]


class OpenAIProvider(LLMProvider):
    """Works with ChatGPT / OpenAI compatible APIs."""

    def __init__(self, model: str = "gpt-4o-mini", api_key: str | None = None):
        from openai import OpenAI

        self.client = OpenAI(api_key=api_key or os.getenv("OPENAI_API_KEY"))
        self.model = model

    def ask(self, prompt: str) -> str:
        r = self.client.chat.completions.create(
            model=self.model,
            messages=[{"role": "user", "content": prompt}],
        )
        return r.choices[0].message.content


class ClaudeProvider(LLMProvider):
    def __init__(self, model: str = "claude-sonnet-4-20250514", api_key: str | None = None):
        import anthropic

        self.client = anthropic.Anthropic(
            api_key=api_key or os.getenv("ANTHROPIC_API_KEY")
        )
        self.model = model

    def ask(self, prompt: str) -> str:
        r = self.client.messages.create(
            model=self.model,
            max_tokens=2048,
            messages=[{"role": "user", "content": prompt}],
        )
        return r.content[0].text


class GeminiProvider(LLMProvider):
    def __init__(self, model: str = "gemini-2.0-flash", api_key: str | None = None):
        import google.generativeai as genai

        genai.configure(api_key=api_key or os.getenv("GOOGLE_API_KEY"))
        self.model = genai.GenerativeModel(model)

    def ask(self, prompt: str) -> str:
        r = self.model.generate_content(prompt)
        return r.text


class GroqProvider(LLMProvider):
    """Groq cloud — fast inference for open-source models."""

    def __init__(self, model: str = "llama-3.3-70b-versatile", api_key: str | None = None):
        from groq import Groq

        self.client = Groq(api_key=api_key or os.getenv("GROQ_API_KEY"))
        self.model = model

    def ask(self, prompt: str) -> str:
        r = self.client.chat.completions.create(
            model=self.model,
            messages=[{"role": "user", "content": prompt}],
        )
        return r.choices[0].message.content


# Provider registry — add new providers here
PROVIDERS: dict[str, type[LLMProvider]] = {
    "ollama": OllamaProvider,
    "openai": OpenAIProvider,
    "chatgpt": OpenAIProvider,  # alias
    "claude": ClaudeProvider,
    "gemini": GeminiProvider,
    "groq": GroqProvider,
}


def make_provider(name: str, model: str | None = None, api_key: str | None = None) -> LLMProvider:
    """Factory: instantiate a provider by name with optional overrides."""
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


# =============================
# Prompts (token-optimised)
# =============================
CHUNK_PROMPT = """\
Ringkas percakapan berikut (Bahasa Indonesia). Format:
- Topik utama
- Poin penting
- Insight
- Keputusan/rekomendasi (jika ada)
- Kutipan menarik (jika ada)

Percakapan:
{chunk}"""

FINAL_PROMPT = """\
Gabungkan ringkasan berikut menjadi laporan lengkap (Bahasa Indonesia):
1. Topik utama
2. Tema besar
3. Insight penting
4. Penjelasan teknis/edukatif
5. Rekomendasi
6. Ringkasan satu paragraf

Lalu tambahkan blok JSON (tanpa penjelasan tambahan) dengan format:
```json
{{"topik_utama":"","tema_besar":[],"insight":[],"rekomendasi":[],"ringkasan_singkat":""}}
Ringkasan bagian: {combined}"""


# =============================
# Pipeline
# =============================
def summarize_chunk(llm: LLMProvider, chunk: str, idx: int) -> str: 
    print(f" Chunk {idx} ...") 
    return llm.ask(CHUNK_PROMPT.format(chunk=chunk))

def summarize_pipeline(llm: LLMProvider, text: str): 
    chunks = chunk_text(text) 
    print(f"Chunks: {len(chunks)}")

    summaries = [summarize_chunk(llm, c, i + 1) for i, c in enumerate(chunks)]

    # Single LLM call for final summary + JSON (saves one round-trip)
    combined = "\n\n".join(summaries)
    print("Generating final summary + JSON ...")
    final_raw = llm.ask(FINAL_PROMPT.format(combined=combined))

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
    out = Path(file_path) 
    out.mkdir(exist_ok=True)
    (out / f"{base}_chunk_summary.txt").write_text(
        "\n\n".join(chunks), encoding="utf-8"
    )
    (out / f"{base}_final_summary.txt").write_text(final_summary, encoding="utf-8")
    (out / f"{base}_summary.json").write_text(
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