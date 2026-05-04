from typing import Any, Dict, List

from utils.summarize_conv import LLMProvider


# =============================
# System prompt
# =============================

SYSTEM_PROMPT = """\
You are a helpful assistant with access to a full timestamped conversation transcript.

Each line in the transcript follows this format:
  [HH:MM:SS → HH:MM:SS] Speaker N: <text>

Your job is to answer questions about the conversation as accurately as possible. \
When relevant, always cite timestamps in your answer using the [HH:MM:SS] format so the \
user can locate the moment in the recording.

You can handle questions like:
- "At what timestamp did they talk about X?"
- "What was discussed between HH:MM:SS and HH:MM:SS?"
- "Summarize the key points from HH:MM:SS to HH:MM:SS."
- "Find moments where the keyword or subject Y was mentioned."

Be concise, precise, and always ground your answers in the transcript.\
"""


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
    history = history or []

    # Build the full prompt
    parts: List[str] = [
        SYSTEM_PROMPT,
        "",
        "=== TRANSCRIPT ===",
        context,
        "=== END OF TRANSCRIPT ===",
    ]

    if language:
        parts.append("")
        parts.append(
            f"IMPORTANT: You MUST respond entirely in {language}. "
            "Do not use any other language in your answer."
        )

    # Append prior turns so the model has conversation context
    if history:
        parts.append("")
        parts.append("=== CONVERSATION HISTORY ===")
        for turn in history:
            role = turn.get("role", "user").capitalize()
            content = turn.get("content", "")
            parts.append(f"{role}: {content}")
        parts.append("=== END OF HISTORY ===")

    # Append the current question
    parts.append("")
    parts.append(f"User: {question}")
    parts.append("Assistant:")

    prompt = "\n".join(parts)
    return llm.ask(prompt)
