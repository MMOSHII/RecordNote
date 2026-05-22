from typing import Any, Dict, List

from app.prompts.chatbot.prompt_builder import ChatbotPromptBuilder
from app.utils.summarize_conv import LLMProvider


_chatbot_prompt_builder = ChatbotPromptBuilder()


# =============================
# Chat helper
# =============================

def chat_with_transcript(
    llm: LLMProvider,
    context: str,
    question: str,
    history: List[Dict[str, Any]] | None = None,
    language: str | None = None,
) -> str:
    """
    Send a question about *context* (a timestamped transcript string) to the LLM.

    *history* is an optional list of previous turns in the form:
        [{"role": "user", "content": "..."}, {"role": "assistant", "content": "..."}, ...]

    *language* is the dominant language detected from the audio transcript
    (e.g. ``"Indonesian"``).  When provided, the model is instructed to respond
    entirely in that language.

    Because ``LLMProvider.ask()`` accepts a single string prompt, the system
    instruction, conversation history, and current question are all combined
    into one prompt before being sent to the model.

    Returns the assistant's answer as a string.
    """
    prompt = _chatbot_prompt_builder.build(
        context=context,
        question=question,
        history=history or [],
        language=language,
        token_budget=4096,
    )
    return llm.ask(prompt)
