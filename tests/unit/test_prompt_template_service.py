from __future__ import annotations

from pathlib import Path

from app.services.prompt_loader_service import PromptLoaderService
from app.services.prompt_template_service import PromptTemplateService


def test_prompt_loader_supports_override_and_runtime_updates(tmp_path: Path):
    prompts_root = tmp_path / "prompts"
    override_root = tmp_path / "override"
    (prompts_root / "summary").mkdir(parents=True)
    (override_root / "summary").mkdir(parents=True)

    (prompts_root / "summary" / "system_prompt.txt").write_text("base", encoding="utf-8")
    (override_root / "summary" / "system_prompt.txt").write_text("override-v1", encoding="utf-8")

    loader = PromptLoaderService(prompts_root=str(prompts_root), override_root=str(override_root))
    assert loader.load(domain="summary", template_name="system_prompt") == "override-v1"

    (override_root / "summary" / "system_prompt.txt").write_text("override-v2", encoding="utf-8")
    assert loader.load(domain="summary", template_name="system_prompt") == "override-v2"


def test_prompt_template_render_interpolates_and_truncates_budget(tmp_path: Path):
    prompts_root = tmp_path / "prompts"
    (prompts_root / "chatbot").mkdir(parents=True)
    (prompts_root / "chatbot" / "system_prompt.txt").write_text("sys", encoding="utf-8")
    (prompts_root / "chatbot" / "user_prompt.txt").write_text("Q={question}", encoding="utf-8")

    svc = PromptTemplateService(loader=PromptLoaderService(prompts_root=str(prompts_root)))
    rendered = svc.build_chat_prompt(
        domain="chatbot",
        system_template="system_prompt",
        user_template="user_prompt",
        user_variables={"question": "x" * 5000},
        token_budget=10,
    )
    assert rendered.startswith("sys")
    assert "truncated due to token budget" in rendered


def test_prompt_template_truncation_message_not_emitted_at_info_level(tmp_path: Path, caplog):
    prompts_root = tmp_path / "prompts"
    (prompts_root / "chatbot").mkdir(parents=True)
    (prompts_root / "chatbot" / "system_prompt.txt").write_text("sys", encoding="utf-8")
    (prompts_root / "chatbot" / "user_prompt.txt").write_text("Q={question}", encoding="utf-8")

    svc = PromptTemplateService(loader=PromptLoaderService(prompts_root=str(prompts_root)))
    with caplog.at_level("INFO", logger="app.services.prompt_template_service"):
        _ = svc.build_chat_prompt(
            domain="chatbot",
            system_template="system_prompt",
            user_template="user_prompt",
            user_variables={"question": "x" * 5000},
            token_budget=10,
        )
    assert "Prompt token budget truncation applied" not in caplog.text
