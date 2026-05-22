#!/usr/bin/env python3
"""
setup_models.py — RecordNote local AI model setup
==================================================

One-stop script for downloading and preparing every local AI model used by
RecordNote in offline / air-gapped mode.  Supported ecosystems:

  • faster-whisper  — speech-to-text (CTranslate2-quantised Whisper)
  • CTranslate2     — NLLB-200 neural machine translation
  • llama.cpp GGUF  — local LLM inference (summarisation, transcript correction)
  • Ollama          — alternative local LLM runtime

Usage
-----
  python setup_models.py              # interactive menu
  python setup_models.py --all        # download everything (sensible defaults)
  python setup_models.py --update     # force re-download even if models exist
  python setup_models.py --list       # list all available models and exit
  python setup_models.py --help       # show all flags

Requirements
------------
  pip install huggingface_hub>=1.9.0   (already in requirements.txt)
  ctranslate2>=4.0.0                   (already in requirements.txt)
  Ollama binary (optional, only needed for Ollama models)
"""

# ─────────────────────────────────────────────────────────────────────────────
# Standard-library imports only — no extra deps needed for the script itself.
# Model-specific deps (huggingface_hub, ctranslate2) are imported lazily so
# the script still starts and prints helpful messages even if they're absent.
# ─────────────────────────────────────────────────────────────────────────────
import argparse
import contextlib
import json
import os
import platform
import shutil
import socket
import subprocess
import sys
import tempfile
import textwrap
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple


# ─────────────────────────────────────────────────────────────────────────────
# Terminal colour helpers (gracefully disabled on Windows / dumb terminals)
# ─────────────────────────────────────────────────────────────────────────────
_USE_COLOR = sys.stdout.isatty() and os.getenv("TERM") != "dumb" and (
    platform.system() != "Windows"
    # Modern Windows terminals (Windows Terminal, PowerShell 7+) support ANSI.
    or os.getenv("WT_SESSION") is not None        # Windows Terminal
    or os.getenv("TERM_PROGRAM") == "vscode"      # VS Code terminal
    or int(os.getenv("ANSICON", "0")) > 0         # ANSICON wrapper
)


def _c(code: str, text: str) -> str:
    """Wrap *text* in an ANSI escape sequence when colours are supported."""
    return f"\033[{code}m{text}\033[0m" if _USE_COLOR else text


def ok(msg: str) -> str:   return _c("32", f"  ✓  {msg}")
def info(msg: str) -> str: return _c("36", f"  ℹ  {msg}")
def warn(msg: str) -> str: return _c("33", f"  ⚠  {msg}")
def err(msg: str) -> str:  return _c("31", f"  ✗  {msg}")
def bold(msg: str) -> str: return _c("1",  msg)
def dim(msg: str) -> str:  return _c("2",  msg)


class SetupError(Exception):
    """Structured setup error carrying a stable category code."""

    def __init__(self, message: str, category: str = "runtime") -> None:
        super().__init__(message)
        self.category = category


@dataclass
class RuntimeCapabilities:
    platform: str
    machine: str
    python_version: str
    has_bash: bool
    has_sh: bool
    has_pwsh: bool
    has_powershell: bool
    has_cmd: bool
    ci: bool
    container: bool
    wsl: bool
    virtualenv: bool
    shell_preference: List[str] = field(default_factory=list)


@dataclass
class StepResult:
    step: str
    action: str
    backend: str
    status: str
    duration_ms: int
    error_code: str = ""
    message: str = ""


def _json_log(payload: Dict[str, Any]) -> None:
    """Emit machine-readable JSON logs to stdout."""
    print(json.dumps(payload, ensure_ascii=False))


def emit_step_log(result: StepResult) -> None:
    _json_log(
        {
            "event": "setup_step",
            "step": result.step,
            "action": result.action,
            "backend": result.backend,
            "status": result.status,
            "duration_ms": result.duration_ms,
            "error_code": result.error_code or None,
            "message": result.message or None,
        }
    )


def detect_runtime_capabilities() -> RuntimeCapabilities:
    sysname = platform.system().lower()
    if "windows" in sysname:
        plat = "windows"
        shell_order = ["pwsh", "powershell", "cmd", "bash", "sh"]
    elif "darwin" in sysname:
        plat = "darwin"
        shell_order = ["bash", "sh", "pwsh", "powershell", "cmd"]
    else:
        plat = "linux"
        shell_order = ["bash", "sh", "pwsh", "powershell", "cmd"]

    ci = any(os.getenv(k) for k in ("CI", "GITHUB_ACTIONS", "BUILD_ID", "TF_BUILD"))
    container = Path("/.dockerenv").exists() or "container" in os.getenv("container", "").lower()
    wsl = "microsoft" in platform.release().lower() or bool(os.getenv("WSL_DISTRO_NAME"))
    virtualenv = hasattr(sys, "real_prefix") or (getattr(sys, "base_prefix", sys.prefix) != sys.prefix)

    return RuntimeCapabilities(
        platform=plat,
        machine=platform.machine(),
        python_version=sys.version.split()[0],
        has_bash=shutil.which("bash") is not None,
        has_sh=shutil.which("sh") is not None,
        has_pwsh=shutil.which("pwsh") is not None,
        has_powershell=shutil.which("powershell") is not None,
        has_cmd=shutil.which("cmd") is not None or plat == "windows",
        ci=ci,
        container=container,
        wsl=wsl,
        virtualenv=virtualenv,
        shell_preference=shell_order,
    )


def _best_shell(caps: RuntimeCapabilities) -> Optional[str]:
    available = {
        "bash": caps.has_bash,
        "sh": caps.has_sh,
        "pwsh": caps.has_pwsh,
        "powershell": caps.has_powershell,
        "cmd": caps.has_cmd,
    }
    for shell in caps.shell_preference:
        if available.get(shell):
            return shell
    return None


def _run_shell(shell: str, command: str, timeout: int = 20) -> subprocess.CompletedProcess:
    if shell in {"bash", "sh"}:
        return subprocess.run([shell, "-lc", command], capture_output=True, text=True, timeout=timeout)
    if shell in {"pwsh", "powershell"}:
        return subprocess.run([shell, "-NoProfile", "-Command", command], capture_output=True, text=True, timeout=timeout)
    return subprocess.run(["cmd", "/c", command], capture_output=True, text=True, timeout=timeout)


def execute_step(
    *,
    step: str,
    action: str,
    caps: RuntimeCapabilities,
    shell_command_builder: Optional[Callable[[str], str]] = None,
    python_action: Optional[Callable[[], Any]] = None,
    acceptable_rc: Tuple[int, ...] = (0,),
) -> Tuple[StepResult, Any]:
    started = time.time()
    shell = _best_shell(caps)

    if shell and shell_command_builder is not None:
        try:
            proc = _run_shell(shell, shell_command_builder(shell))
            if proc.returncode in acceptable_rc:
                result = StepResult(
                    step=step,
                    action=action,
                    backend="shell",
                    status="ok",
                    duration_ms=int((time.time() - started) * 1000),
                    message=(proc.stdout or "").strip(),
                )
                emit_step_log(result)
                return result, proc
            if python_action is None:
                result = StepResult(
                    step=step,
                    action=action,
                    backend="shell",
                    status="error",
                    duration_ms=int((time.time() - started) * 1000),
                    error_code="shell_command_failed",
                    message=(proc.stderr or proc.stdout or "").strip(),
                )
                emit_step_log(result)
                return result, proc
        except Exception as exc:
            if python_action is None:
                result = StepResult(
                    step=step,
                    action=action,
                    backend="shell",
                    status="error",
                    duration_ms=int((time.time() - started) * 1000),
                    error_code="shell_runtime_failure",
                    message=str(exc),
                )
                emit_step_log(result)
                return result, None

    if python_action is None:
        result = StepResult(
            step=step,
            action=action,
            backend="python",
            status="error",
            duration_ms=int((time.time() - started) * 1000),
            error_code="missing_python_fallback",
        )
        emit_step_log(result)
        return result, None

    try:
        value = python_action()
        result = StepResult(
            step=step,
            action=action,
            backend="python",
            status="ok",
            duration_ms=int((time.time() - started) * 1000),
        )
        emit_step_log(result)
        return result, value
    except Exception as exc:
        result = StepResult(
            step=step,
            action=action,
            backend="python",
            status="error",
            duration_ms=int((time.time() - started) * 1000),
            error_code="python_fallback_failed",
            message=str(exc),
        )
        emit_step_log(result)
        return result, None


@contextlib.contextmanager
def file_lock(lock_path: Path):
    """Cross-platform file lock via O_EXCL lock file."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fd: Optional[int] = None
    try:
        while True:
            try:
                fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, str(os.getpid()).encode("utf-8"))
                break
            except FileExistsError:
                time.sleep(0.2)
        yield
    finally:
        if fd is not None:
            os.close(fd)
        with contextlib.suppress(FileNotFoundError):
            lock_path.unlink()


def atomic_write_text(path: Path, content: str) -> None:
    """Atomic file write to avoid partially written config artifacts."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=str(path.parent), delete=False) as tmp:
        tmp.write(content)
        tmp_name = tmp.name
    os.replace(tmp_name, path)


# ─────────────────────────────────────────────────────────────────────────────
# Filesystem layout — kept in sync with the paths used by the application code
#
#   app/utils/transcribe.py  → MODEL_DIR = f"models/faster-whisper-{MODEL_SIZE}"
#   app/utils/translate.py   → DEFAULT_CT2_DIR = "models/nllb-200-distilled-600M-ct2"
#   .env / LlamaCppProvider → LLAMA_CPP_MODEL_PATH (configurable)
# ─────────────────────────────────────────────────────────────────────────────
SCRIPT_DIR = Path(__file__).resolve().parent
MODELS_DIR = SCRIPT_DIR / "models"
GGUF_DIR   = MODELS_DIR / "gguf"


# ─────────────────────────────────────────────────────────────────────────────
# Model catalogues
# ─────────────────────────────────────────────────────────────────────────────

# faster-whisper sizes — each maps to a Systran HuggingFace repo.
# local_dir must match MODEL_DIR in app/utils/transcribe.py for drop-in use.
WHISPER_MODELS: Dict[str, Dict[str, Any]] = {
    "tiny": {
        "repo":        "Systran/faster-whisper-tiny",
        "local_dir":   MODELS_DIR / "faster-whisper-tiny",
        "description": "Tiny  (~39 MB)  — fastest, lowest accuracy",
        "vram_gb":     0.5,
    },
    "base": {
        "repo":        "Systran/faster-whisper-base",
        "local_dir":   MODELS_DIR / "faster-whisper-base",
        "description": "Base  (~74 MB)  — good balance for short clips",
        "vram_gb":     0.5,
    },
    "small": {
        "repo":        "Systran/faster-whisper-small",
        "local_dir":   MODELS_DIR / "faster-whisper-small",
        "description": "Small (~244 MB) — solid accuracy on most languages",
        "vram_gb":     1.0,
    },
    "medium": {
        "repo":        "Systran/faster-whisper-medium",
        "local_dir":   MODELS_DIR / "faster-whisper-medium",
        "description": "Medium (~769 MB) — recommended default ✓",
        "vram_gb":     2.0,
    },
    "large-v3": {
        "repo":        "Systran/faster-whisper-large-v3",
        "local_dir":   MODELS_DIR / "faster-whisper-large-v3",
        "description": "Large v3 (~3 GB) — best accuracy",
        "vram_gb":     6.0,
    },
}

# CTranslate2 translation models (NLLB-200).
# ct2_dir must match DEFAULT_CT2_DIR in app/utils/translate.py for the 600M variant.
CT2_MODELS: Dict[str, Dict[str, Any]] = {
    "nllb-200-600M": {
        "hf_repo":     "facebook/nllb-200-distilled-600M",
        "ct2_dir":     MODELS_DIR / "nllb-200-distilled-600M-ct2",
        "description": "NLLB-200 distilled 600M — 200+ languages, ~1.4 GB (int8)",
        "vram_gb":     1.0,
    },
    "nllb-200-1.3B": {
        "hf_repo":     "facebook/nllb-200-distilled-1.3B",
        "ct2_dir":     MODELS_DIR / "nllb-200-distilled-1.3B-ct2",
        "description": "NLLB-200 distilled 1.3B — higher accuracy, ~2.6 GB (int8)",
        "vram_gb":     3.0,
    },
}

# GGUF models for llama.cpp — downloaded from HuggingFace via huggingface_hub.
# After download, set LLAMA_CPP_MODEL_PATH in your .env to the local path shown
# in the summary.
GGUF_MODELS: Dict[str, Dict[str, Any]] = {
    "qwen2.5-7b-instruct": {
        "repo":        "bartowski/Qwen2.5-7B-Instruct-GGUF",
        "filename":    "Qwen2.5-7B-Instruct-Q4_K_M.gguf",
        "description": "Qwen 2.5 7B Instruct Q4_K_M (~4.4 GB) — recommended default ✓",
        "vram_gb":     6.0,
    },
    "llama3.2-3b-instruct": {
        "repo":        "bartowski/Llama-3.2-3B-Instruct-GGUF",
        "filename":    "Llama-3.2-3B-Instruct-Q4_K_M.gguf",
        "description": "Llama 3.2 3B Instruct Q4_K_M (~2.0 GB) — lightweight / CPU-friendly",
        "vram_gb":     3.0,
    },
    "mistral-7b-instruct": {
        "repo":        "TheBloke/Mistral-7B-Instruct-v0.2-GGUF",
        "filename":    "mistral-7b-instruct-v0.2.Q4_K_M.gguf",
        "description": "Mistral 7B Instruct v0.2 Q4_K_M (~4.4 GB)",
        "vram_gb":     6.0,
    },
    "phi3.5-mini-instruct": {
        "repo":        "bartowski/Phi-3.5-mini-instruct-GGUF",
        "filename":    "Phi-3.5-mini-instruct-Q4_K_M.gguf",
        "description": "Phi 3.5 Mini Instruct Q4_K_M (~2.2 GB) — very efficient",
        "vram_gb":     3.0,
    },
    "gemma-3-4b-instruct": {
        "repo":        "bartowski/gemma-3-4b-it-GGUF",
        "filename":    "gemma-3-4b-it-Q4_K_M.gguf",
        "description": "Gemma 3 4B Instruct Q4_K_M (~2.5 GB) — Google's model",
        "vram_gb":     4.0,
    },
}

# Ollama model tags — pulled via `ollama pull <tag>`.
OLLAMA_MODELS: Dict[str, Dict[str, Any]] = {
    "llama3.1:8b": {
        "description": "Meta Llama 3.1 8B — general purpose ✓",
        "vram_gb":     6.0,
    },
    "qwen2.5:7b": {
        "description": "Alibaba Qwen 2.5 7B — multilingual, great for Indonesian",
        "vram_gb":     6.0,
    },
    "mistral:7b": {
        "description": "Mistral 7B — fast and capable",
        "vram_gb":     6.0,
    },
    "phi3:mini": {
        "description": "Microsoft Phi-3 Mini — very efficient (3.8B params)",
        "vram_gb":     3.0,
    },
    "codellama:7b": {
        "description": "Meta CodeLlama 7B — code generation",
        "vram_gb":     6.0,
    },
    "deepseek-r1:7b": {
        "description": "DeepSeek-R1 7B — reasoning-focused",
        "vram_gb":     6.0,
    },
}


# ─────────────────────────────────────────────────────────────────────────────
# Dependency checker
# ─────────────────────────────────────────────────────────────────────────────

def _has_network(host: str, port: int = 443, timeout: float = 3.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _shell_which(name: str, caps: RuntimeCapabilities) -> bool:
    def shell_cmd(shell: str) -> str:
        if shell in {"bash", "sh"}:
            return f"command -v {name} >/dev/null"
        if shell in {"pwsh", "powershell"}:
            return f"if (Get-Command {name} -ErrorAction SilentlyContinue) {{ exit 0 }} else {{ exit 1 }}"
        return f"where {name} >nul 2>nul"

    def py_fallback() -> bool:
        return shutil.which(name) is not None

    result, value = execute_step(
        step="dependency",
        action=f"which:{name}",
        caps=caps,
        shell_command_builder=shell_cmd,
        python_action=py_fallback,
        acceptable_rc=(0,),
    )
    if isinstance(value, subprocess.CompletedProcess):
        return value.returncode == 0
    return bool(value) and result.status == "ok"


def check_dependencies(caps: RuntimeCapabilities, need_ollama: bool = False) -> Tuple[bool, List[str]]:
    """
    Verify that required tools and Python packages are available.

    Returns True when all required dependencies are present; prints warnings
    for optional ones that are missing.
    """
    all_ok = True
    warnings_list: List[str] = []

    # ── Python version ────────────────────────────────────────────────────────
    if sys.version_info < (3, 10):
        print(err(f"Python 3.10+ required (found {sys.version.split()[0]})."))
        all_ok = False
    else:
        print(ok(f"Python {sys.version.split()[0]}"))

    # ── huggingface_hub (needed for all HF downloads) ─────────────────────────
    try:
        import huggingface_hub  # noqa: F401
        print(ok("huggingface_hub is installed"))
    except ImportError:
        print(err("huggingface_hub not found.  Run: pip install huggingface_hub>=1.9.0"))
        all_ok = False

    # ── ctranslate2 (needed for CTranslate2 conversion) ──────────────────────
    try:
        import ctranslate2  # noqa: F401
        print(ok("ctranslate2 is installed"))
    except ImportError:
        msg = "ctranslate2 not found — CTranslate2 models will be unavailable."
        print(warn(msg))
        print(dim("       Install with: pip install 'ctranslate2>=4.0.0'"))
        warnings_list.append(msg)

    # ── transformers (needed for CTranslate2 tokenizer) ──────────────────────
    try:
        import transformers  # noqa: F401
        print(ok("transformers is installed"))
    except ImportError:
        msg = "transformers not found — CTranslate2 conversion will fail."
        print(warn(msg))
        print(dim("       Install with: pip install 'transformers>=4.48.0'"))
        warnings_list.append(msg)

    # ── llama-cpp-python (needed to USE downloaded GGUF models) ──────────────
    try:
        import llama_cpp  # noqa: F401
        print(ok("llama-cpp-python is installed"))
    except ImportError:
        msg = "llama-cpp-python not found — GGUF models can be downloaded but not used until installed."
        print(warn(msg))
        print(dim("       not used until installed: pip install 'llama-cpp-python>=0.2.0'"))
        warnings_list.append(msg)

    # ── Ollama binary (only required when pulling Ollama models) ─────────────
    has_ollama = _shell_which("ollama", caps)
    if has_ollama:
        print(ok("Ollama binary found"))
    else:
        msg = "Ollama binary not found — Ollama models cannot be downloaded."
        if need_ollama:
            print(err(msg))
            all_ok = False
        else:
            print(warn(msg))
            print(dim("       Install from: https://ollama.com/download"))
            warnings_list.append(msg)

    return all_ok, warnings_list


# ─────────────────────────────────────────────────────────────────────────────
# GPU detector
# ─────────────────────────────────────────────────────────────────────────────

def _nvidia_vram_gb() -> Optional[float]:
    """Return total VRAM in GB for the first NVIDIA GPU, or None."""
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
            stderr=subprocess.DEVNULL,
            text=True,
        )
        mb = float(out.strip().splitlines()[0])
        return mb / 1024
    except Exception:
        return None


def _apple_silicon() -> bool:
    """Return True when running on Apple Silicon (unified memory GPU)."""
    return platform.system() == "Darwin" and platform.machine() == "arm64"


def _rocm_available() -> bool:
    """Return True when an AMD ROCm-capable GPU appears to be present."""
    return shutil.which("rocminfo") is not None or os.path.exists("/dev/kfd")


def detect_gpu() -> Dict[str, Any]:
    """
    Probe the current machine for GPU capabilities.

    Returns a dict with keys:
      type      – 'nvidia' | 'apple_silicon' | 'amd_rocm' | 'cpu'
      vram_gb   – detected VRAM (None if unknown / unified memory)
      label     – human-readable description
    """
    vram = _nvidia_vram_gb()
    if vram is not None:
        return {"type": "nvidia", "vram_gb": vram, "label": f"NVIDIA GPU ({vram:.0f} GB VRAM)"}

    if _apple_silicon():
        return {"type": "apple_silicon", "vram_gb": None,
                "label": "Apple Silicon (unified memory)"}

    if _rocm_available():
        return {"type": "amd_rocm", "vram_gb": None, "label": "AMD GPU (ROCm)"}

    return {"type": "cpu", "vram_gb": 0, "label": "CPU only (no dedicated GPU detected)"}


def recommend_sizes(gpu: Dict[str, Any]) -> str:
    """Return a one-line recommendation string based on detected GPU."""
    vram = gpu.get("vram_gb") or 0
    gtype = gpu["type"]

    if gtype == "apple_silicon":
        return "Apple Silicon: all model sizes work well via Metal."
    if gtype in ("nvidia", "amd_rocm"):
        if vram >= 16:
            return "≥16 GB VRAM — large-v3 Whisper, 7B+ GGUF/Ollama models are fine."
        if vram >= 8:
            return "8–16 GB VRAM — medium/large Whisper, 7B GGUF/Ollama models."
        if vram >= 4:
            return "4–8 GB VRAM — medium Whisper, 3–4B GGUF/Ollama models."
        return "< 4 GB VRAM — use base/small Whisper, tiny GGUF or CPU-only inference."
    return "CPU only — use small/base Whisper; for LLMs pick 3B models (Q4_K_M)."


# ─────────────────────────────────────────────────────────────────────────────
# Existence checks
# ─────────────────────────────────────────────────────────────────────────────

def _whisper_exists(cfg: Dict[str, Any]) -> bool:
    d = Path(cfg["local_dir"])
    return d.exists() and any(d.iterdir())


def _ct2_exists(cfg: Dict[str, Any]) -> bool:
    return (Path(cfg["ct2_dir"]) / "model.bin").exists()


def _gguf_exists(cfg: Dict[str, Any]) -> bool:
    return (GGUF_DIR / cfg["filename"]).exists()


def _ollama_model_exists(tag: str, caps: RuntimeCapabilities) -> bool:
    """Return True when the Ollama tag is already pulled locally."""

    key = tag.split(":")[0]

    def shell_cmd(shell: str) -> str:
        if shell in {"bash", "sh"}:
            return f"ollama list | grep -E '^({key})[: ]' >/dev/null"
        if shell in {"pwsh", "powershell"}:
            return f"$o=ollama list; if($o -match '^{key}[: ]'){{exit 0}} else {{exit 1}}"
        return f"ollama list | findstr /R /C:\"^{key}[: ]\" >nul"

    def py_fallback() -> bool:
        result = subprocess.run(["ollama", "list"], capture_output=True, text=True, timeout=10)
        return key in result.stdout

    _, value = execute_step(
        step="ollama_check",
        action=f"check_model:{tag}",
        caps=caps,
        shell_command_builder=shell_cmd,
        python_action=py_fallback,
        acceptable_rc=(0,),
    )
    if isinstance(value, subprocess.CompletedProcess):
        return value.returncode == 0
    return bool(value)


# ─────────────────────────────────────────────────────────────────────────────
# Downloaders
# ─────────────────────────────────────────────────────────────────────────────

def download_whisper(sizes: List[str], force: bool = False) -> List[str]:
    """
    Download faster-whisper models from HuggingFace.

    Uses huggingface_hub.snapshot_download which:
      • Shows a tqdm progress bar automatically.
      • Resumes interrupted downloads via local cache.
      • Skips already-downloaded files (unless *force* is True).
    """
    try:
        from huggingface_hub import snapshot_download
    except ImportError:
        print(err("huggingface_hub is required.  Run: pip install huggingface_hub>=1.9.0"))
        return []

    installed: List[str] = []
    for size in sizes:
        cfg = WHISPER_MODELS[size]
        local_dir = Path(cfg["local_dir"])

        if not force and _whisper_exists(cfg):
            print(ok(f"Whisper {size} already exists — skipping (use --update to refresh)"))
            installed.append(str(local_dir))
            continue

        print(bold(f"\n⬇  Downloading faster-whisper-{size} …"))
        local_dir.mkdir(parents=True, exist_ok=True)
        try:
            snapshot_download(
                repo_id=cfg["repo"],
                local_dir=str(local_dir),
                local_dir_use_symlinks=False,
                # Exclude large non-essential files (original PyTorch weights etc.)
                ignore_patterns=["*.msgpack", "*.h5", "flax_model*", "tf_model*"],
            )
            print(ok(f"Whisper {size} → {local_dir}"))
            installed.append(str(local_dir))
        except Exception as exc:
            print(err(f"Failed to download Whisper {size}: {exc}"))

    return installed


def download_ctranslate2(model_keys: List[str], force: bool = False) -> List[str]:
    """
    Download an HF model and convert it to CTranslate2 int8 format.

    ctranslate2.converters.TransformersConverter handles the conversion;
    the resulting model.bin is stored in cfg['ct2_dir'].
    """
    try:
        from ctranslate2.converters import TransformersConverter
    except ImportError:
        print(err("ctranslate2>=4.0.0 is required for model conversion."))
        return []

    installed: List[str] = []
    for key in model_keys:
        cfg = CT2_MODELS[key]
        ct2_dir = Path(cfg["ct2_dir"])

        if not force and _ct2_exists(cfg):
            print(ok(f"CTranslate2 {key} already exists — skipping (use --update to refresh)"))
            installed.append(str(ct2_dir))
            continue

        print(bold(f"\n⬇  Converting {cfg['hf_repo']} → CTranslate2 int8 …"))
        print(dim("   (one-time conversion; this may take a few minutes)"))
        ct2_dir.mkdir(parents=True, exist_ok=True)
        try:
            converter = TransformersConverter(cfg["hf_repo"], low_cpu_mem_usage=True)
            converter.convert(str(ct2_dir), quantization="int8", force=force)
            print(ok(f"CTranslate2 {key} → {ct2_dir}"))
            installed.append(str(ct2_dir))
        except Exception as exc:
            print(err(f"Failed to convert {key}: {exc}"))

    return installed


def download_gguf(model_keys: List[str], force: bool = False) -> List[str]:
    """
    Download GGUF model files from HuggingFace.

    Uses huggingface_hub.hf_hub_download which:
      • Shows a tqdm progress bar automatically.
      • Is resumable — incomplete downloads are continued, not restarted.
      • Caches in ~/.cache/huggingface/ then copies to GGUF_DIR.
    """
    try:
        from huggingface_hub import hf_hub_download
    except ImportError:
        print(err("huggingface_hub is required.  Run: pip install huggingface_hub>=1.9.0"))
        return []

    GGUF_DIR.mkdir(parents=True, exist_ok=True)
    installed: List[str] = []

    for key in model_keys:
        cfg = GGUF_MODELS[key]
        dest = GGUF_DIR / cfg["filename"]

        if not force and _gguf_exists(cfg):
            print(ok(f"GGUF {key} already exists — skipping (use --update to refresh)"))
            installed.append(str(dest))
            continue

        print(bold(f"\n⬇  Downloading GGUF {key} …"))
        try:
            # hf_hub_download downloads to the HF cache then returns the path.
            # We copy/move it to our GGUF_DIR for a tidy layout.
            cached = hf_hub_download(
                repo_id=cfg["repo"],
                filename=cfg["filename"],
            )
            # Only copy when the cached file is not already inside GGUF_DIR.
            cached_path = Path(cached)
            if cached_path.resolve() != dest.resolve():
                import shutil as _shutil
                _shutil.copy2(cached, dest)
            print(ok(f"GGUF {key} → {dest}"))
            installed.append(str(dest))
        except Exception as exc:
            print(err(f"Failed to download GGUF {key}: {exc}"))

    return installed


def pull_ollama_models(model_tags: List[str], force: bool = False) -> List[str]:
    """
    Pull Ollama models using the `ollama pull` CLI command.

    Streams stdout so the user sees Ollama's own progress output.
    """
    if shutil.which("ollama") is None:
        print(err("Ollama binary not found.  Install from https://ollama.com/download"))
        return []

    installed: List[str] = []
    for tag in model_tags:
        if not force and _ollama_model_exists(tag):
            print(ok(f"Ollama {tag} already pulled — skipping (use --update to refresh)"))
            installed.append(tag)
            continue

        print(bold(f"\n⬇  Pulling Ollama model: {tag} …"))
        try:
            # Run `ollama pull` and let its output stream directly to the terminal
            # so the user sees Ollama's own progress bar.
            result = subprocess.run(
                ["ollama", "pull", tag],
                check=True,
            )
            print(ok(f"Ollama {tag} pulled successfully"))
            installed.append(tag)
        except subprocess.CalledProcessError as exc:
            print(err(f"ollama pull {tag} failed (exit code {exc.returncode})"))
        except FileNotFoundError:
            print(err("Ollama binary disappeared mid-run."))
            break

    return installed


# ─────────────────────────────────────────────────────────────────────────────
# Interactive selection menu
# ─────────────────────────────────────────────────────────────────────────────

def _print_catalog(
    title: str,
    catalog: Dict[str, Dict[str, Any]],
    recommended: Optional[str] = None,
    vram_gb: Optional[float] = None,
) -> None:
    """Print a numbered list of models with their descriptions."""
    print(f"\n{bold(title)}")
    print(dim("  " + "─" * 66))
    for i, (key, cfg) in enumerate(catalog.items(), 1):
        mark = ""
        if recommended and key == recommended:
            mark = _c("32", " ← recommended")
        elif vram_gb is not None and cfg.get("vram_gb", 0) > vram_gb:
            mark = _c("33", " (may be too large for your GPU)")
        desc = cfg.get("description", key)
        print(f"  {dim(str(i)+'.'):>5}  {key:<30} {dim(desc)}{mark}")
    print(f"  {dim('0.'):>5}  {'(none — skip this category)':<30}")


def _ask_choices(catalog: Dict[str, Dict[str, Any]]) -> List[str]:
    """
    Prompt the user to pick one or more entries from *catalog*.

    Accepts: space/comma-separated numbers, 'all', or '0' to skip.
    Returns a list of selected keys.
    """
    keys = list(catalog.keys())
    while True:
        raw = input(dim("  Enter numbers (e.g. 1 3), 'all', or 0 to skip: ")).strip()
        if raw in ("0", ""):
            return []
        if raw.lower() == "all":
            return keys
        parts = raw.replace(",", " ").split()
        try:
            chosen = []
            for p in parts:
                idx = int(p)
                if idx == 0:
                    return []
                if 1 <= idx <= len(keys):
                    chosen.append(keys[idx - 1])
                else:
                    raise ValueError
            return list(dict.fromkeys(chosen))  # deduplicate, preserve order
        except ValueError:
            print(warn(f"Invalid input '{raw}'. Use numbers 1-{len(keys)}, 'all', or 0."))


def interactive_menu(gpu: Dict[str, Any]) -> Tuple[
    List[str], List[str], List[str], List[str]
]:
    """
    Run the interactive model-selection wizard.

    Returns (whisper_sizes, ct2_keys, gguf_keys, ollama_tags).
    """
    vram = gpu.get("vram_gb")  # may be None for Apple Silicon

    print(bold("\n╔══════════════════════════════════════════════════╗"))
    print(bold("║       RecordNote — Local Model Setup Wizard      ║"))
    print(bold("╚══════════════════════════════════════════════════╝"))
    print(f"\n  Detected hardware: {gpu['label']}")
    print(f"  {info(recommend_sizes(gpu))}")

    # ── Whisper ───────────────────────────────────────────────────────────────
    _print_catalog("1.  faster-whisper  (speech-to-text)", WHISPER_MODELS,
                   recommended="medium", vram_gb=vram)
    whisper_sizes = _ask_choices(WHISPER_MODELS)

    # ── CTranslate2 ───────────────────────────────────────────────────────────
    _print_catalog("2.  CTranslate2 / NLLB-200  (translation)", CT2_MODELS,
                   recommended="nllb-200-600M", vram_gb=vram)
    ct2_keys = _ask_choices(CT2_MODELS)

    # ── GGUF ──────────────────────────────────────────────────────────────────
    _print_catalog("3.  llama.cpp GGUF  (local LLM — summarisation)", GGUF_MODELS,
                   recommended="qwen2.5-7b-instruct", vram_gb=vram)
    gguf_keys = _ask_choices(GGUF_MODELS)

    # ── Ollama ────────────────────────────────────────────────────────────────
    ollama_available = shutil.which("ollama") is not None
    if not ollama_available:
        print(warn("\n4.  Ollama  — binary not found, skipping."))
        print(dim("       Install from https://ollama.com/download to enable."))
        ollama_tags: List[str] = []
    else:
        _print_catalog("4.  Ollama  (pull via ollama CLI)", OLLAMA_MODELS,
                       recommended="llama3.1:8b", vram_gb=vram)
        ollama_tags = _ask_choices(OLLAMA_MODELS)

    return whisper_sizes, ct2_keys, gguf_keys, ollama_tags


# ─────────────────────────────────────────────────────────────────────────────
# Installation summary
# ─────────────────────────────────────────────────────────────────────────────

def print_summary(
    whisper_paths: List[str],
    ct2_paths:     List[str],
    gguf_paths:    List[str],
    ollama_tags:   List[str],
) -> None:
    """Print a table of installed models and configuration hints."""
    print(bold("\n\n╔══════════════════════════════════════════════════╗"))
    print(bold("║            Installation Summary                  ║"))
    print(bold("╚══════════════════════════════════════════════════╝\n"))

    def _section(title: str, items: List[str], prefix: str = "") -> None:
        print(f"  {bold(title)}")
        if items:
            for p in items:
                print(f"      {ok(prefix + p)}")
        else:
            print(f"      {dim('(none installed)')}")
        print()

    _section("faster-whisper models:", whisper_paths)
    _section("CTranslate2 models:  ", ct2_paths)
    _section("GGUF models:         ", gguf_paths)
    _section("Ollama models:       ", ollama_tags, prefix="tag: ")

    # ── Configuration hints ──────────────────────────────────────────────────
    print(bold("  Configuration hints"))
    print(dim("  " + "─" * 66))

    if gguf_paths:
        print(f"\n  {info('llama.cpp — set in your .env file:')}")
        for p in gguf_paths:
            print(f"      {_c('33', f'LLAMA_CPP_MODEL_PATH={p}')}")
        print(dim("      (choose whichever GGUF model you prefer as the default)"))

    if whisper_paths:
        # The app reads MODEL_SIZE from its own source; remind the user.
        sizes = [Path(p).name.replace("faster-whisper-", "") for p in whisper_paths]
        size_str = " | ".join(sizes)
        inner_text = f'MODEL_SIZE = "{sizes[0]}"'
        print(f"\n  {info('Whisper — edit MODEL_SIZE in app/utils/transcribe.py:')}")
        print(f"      {_c('33', inner_text)}  {dim(f'# available: {size_str}')}")

    if ct2_paths:
        print(f"\n  {info('CTranslate2 — already auto-detected by app/utils/translate.py')}")
        for p in ct2_paths:
            print(f"      {dim(p)}")

    print()


# ─────────────────────────────────────────────────────────────────────────────
# List-all mode (--list flag)
# ─────────────────────────────────────────────────────────────────────────────

def print_all_models() -> None:
    """Print every available model in every catalogue and exit."""

    def _table(title: str, catalog: Dict[str, Dict[str, Any]]) -> None:
        print(bold(f"\n{title}"))
        print(dim("  " + "─" * 70))
        for key, cfg in catalog.items():
            desc = cfg.get("description", "")
            vram = cfg.get("vram_gb")
            vram_str = f" [{vram} GB VRAM]" if vram else ""
            print(f"    {key:<34} {dim(desc)}{dim(vram_str)}")

    _table("faster-whisper models", WHISPER_MODELS)
    _table("CTranslate2 / NLLB-200 models", CT2_MODELS)
    _table("GGUF models (llama.cpp)", GGUF_MODELS)
    _table("Ollama models", OLLAMA_MODELS)
    print()


# ─────────────────────────────────────────────────────────────────────────────
# Default 'sensible' selections used by --all
# ─────────────────────────────────────────────────────────────────────────────

def default_selections(gpu: Dict[str, Any]) -> Tuple[
    List[str], List[str], List[str], List[str]
]:
    """
    Return a sensible default set of models based on available GPU VRAM.

    Used when `--all` is passed so users don't have to pick interactively.
    """
    vram = gpu.get("vram_gb") or 0
    gtype = gpu["type"]

    # Apple Silicon has plenty of unified memory — go for the good defaults.
    if gtype == "apple_silicon" or vram >= 8:
        whisper = ["medium"]
        gguf    = ["qwen2.5-7b-instruct"]
        ollama  = ["llama3.1:8b"]
    elif vram >= 4:
        whisper = ["small"]
        gguf    = ["llama3.2-3b-instruct"]
        ollama  = ["phi3:mini"]
    else:  # CPU-only or very limited GPU
        whisper = ["base"]
        gguf    = ["llama3.2-3b-instruct"]
        ollama  = ["phi3:mini"]

    # Always include the default 600M translation model.
    ct2 = ["nllb-200-600M"]

    # Skip Ollama if the binary is not installed.
    if shutil.which("ollama") is None:
        ollama = []

    return whisper, ct2, gguf, ollama


# ─────────────────────────────────────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        prog="setup_models.py",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description=textwrap.dedent("""\
            RecordNote — local AI model setup utility.

            Downloads and prepares faster-whisper, CTranslate2, GGUF (llama.cpp),
            and Ollama models for offline operation.
        """),
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Non-interactively download a sensible default set of models.",
    )
    parser.add_argument(
        "--update",
        action="store_true",
        help="Force re-download / re-conversion even if models already exist.",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="Print all available models in every category and exit.",
    )
    parser.add_argument(
        "--skip-deps",
        action="store_true",
        help="Skip the dependency check at startup.",
    )
    args = parser.parse_args()

    # ── --list: just print the catalogue and exit ─────────────────────────────
    if args.list:
        print_all_models()
        sys.exit(0)

    # ── Dependency check ──────────────────────────────────────────────────────
    if not args.skip_deps:
        print(bold("\n── Dependency check ─────────────────────────────────────────────────"))
        check_dependencies()

    # ── GPU detection ─────────────────────────────────────────────────────────
    print(bold("\n── Hardware detection ───────────────────────────────────────────────"))
    gpu = detect_gpu()
    print(info(f"GPU: {gpu['label']}"))
    print(info(f"Recommendation: {recommend_sizes(gpu)}"))

    # ── Model selection ───────────────────────────────────────────────────────
    if args.all:
        whisper_sizes, ct2_keys, gguf_keys, ollama_tags = default_selections(gpu)
        print(bold("\n── Default selections (--all) ───────────────────────────────────────"))
        print(info(f"Whisper:      {whisper_sizes or '(none)'}"))
        print(info(f"CTranslate2:  {ct2_keys or '(none)'}"))
        print(info(f"GGUF:         {gguf_keys or '(none)'}"))
        print(info(f"Ollama:       {ollama_tags or '(none)'}"))
    else:
        whisper_sizes, ct2_keys, gguf_keys, ollama_tags = interactive_menu(gpu)

    # ── Nothing selected ──────────────────────────────────────────────────────
    if not any([whisper_sizes, ct2_keys, gguf_keys, ollama_tags]):
        print(warn("\nNo models selected — nothing to do."))
        sys.exit(0)

    # ── Downloads ─────────────────────────────────────────────────────────────
    force = args.update
    print(bold("\n── Downloading / preparing models ───────────────────────────────────"))

    whisper_paths = download_whisper(whisper_sizes, force=force)
    ct2_paths     = download_ctranslate2(ct2_keys, force=force)
    gguf_paths    = download_gguf(gguf_keys, force=force)
    ollama_done   = pull_ollama_models(ollama_tags, force=force)

    # ── Summary ───────────────────────────────────────────────────────────────
    print_summary(whisper_paths, ct2_paths, gguf_paths, ollama_done)


if __name__ == "__main__":
    main()
