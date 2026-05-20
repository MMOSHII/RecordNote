import pytest

from app.core.llm_errors import LLMProviderError
from utils.summarize_conv import LlamaCppProvider, OpenAIProvider


def test_openai_provider_ask_wraps_provider_errors():
    provider = OpenAIProvider.__new__(OpenAIProvider)
    provider._provider_name = "openai"
    provider._model_name = "gpt-4o-mini"

    class _Completions:
        @staticmethod
        def create(*args, **kwargs):  # noqa: ANN002, ANN003
            raise RuntimeError("boom")

    class _Chat:
        completions = _Completions()

    class _Client:
        chat = _Chat()

    provider.client = _Client()
    provider.model = "gpt-4o-mini"

    with pytest.raises(LLMProviderError) as exc_info:
        provider.ask("hello")

    assert exc_info.value.provider == "openai"
    assert exc_info.value.model == "gpt-4o-mini"
    assert "request failed: boom" in exc_info.value.message


def test_llamacpp_provider_ask_wraps_provider_errors():
    provider = LlamaCppProvider.__new__(LlamaCppProvider)
    provider._provider_name = "llama_cpp"
    provider._model_name = "/models/test.gguf"

    class _FakeLlama:
        @staticmethod
        def create_chat_completion(*args, **kwargs):  # noqa: ANN002, ANN003
            raise RuntimeError("context overflow")

    provider._llm = _FakeLlama()

    with pytest.raises(LLMProviderError) as exc_info:
        provider.ask("hello")

    assert exc_info.value.provider == "llama_cpp"
    assert exc_info.value.model == "/models/test.gguf"
    assert "request failed: context overflow" in exc_info.value.message
