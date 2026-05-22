from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

import importlib.util

_SUMMARIZE_PATH = Path(__file__).resolve().parents[2] / "app" / "utils" / "summarize_conv.py"
_SPEC = importlib.util.spec_from_file_location("summarize_conv_under_test", _SUMMARIZE_PATH)
assert _SPEC and _SPEC.loader
summarize_conv = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(summarize_conv)


class _DummyLLM(summarize_conv.LLMProvider):
    def ask(self, prompt: str) -> str:
        return "```json\n{\"ok\": true}\n```"


class _FakeFuture:
    def __init__(self, value: Any):
        self._value = value

    def result(self):
        return self._value


class _FakeExecutor:
    created_workers: int | None = None

    def __init__(self, max_workers: int, thread_name_prefix: str | None = None):
        _FakeExecutor.created_workers = max_workers

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def submit(self, fn, *args, **kwargs):
        return _FakeFuture(fn(*args, **kwargs))


def _fake_as_completed(futures):
    for future in futures:
        yield future


@pytest.mark.parametrize("text", ["a" * 4000])
def test_summarize_pipeline_uses_threadpool_for_multiple_chunks(monkeypatch, text: str):
    monkeypatch.setenv("SUMMARY_MAX_WORKERS", "3")
    monkeypatch.setattr(summarize_conv, "ThreadPoolExecutor", _FakeExecutor)
    monkeypatch.setattr(summarize_conv, "as_completed", _fake_as_completed)

    llm = _DummyLLM()
    summaries, final, payload = summarize_conv.summarize_pipeline(llm, text, language="English")

    assert len(summaries) > 1
    assert _FakeExecutor.created_workers == 3
    assert isinstance(final, str)
    assert payload == {"ok": True}
