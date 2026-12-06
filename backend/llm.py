# G.H.O.S.T. - LLM Service
# Sends user messages to Google Gemini and prepares replies to be spoken aloud.

import logging
import re
import time

from backend.config import GEMINI_API_KEY, GEMINI_TIMEOUT_SECONDS, GEMINI_FALLBACK_MODEL, GEMINI_MODEL, GEMINI_THINKING_LEVEL
from backend.gemini_retry import MAX_RETRIES, GeminiBusyError, call_with_retry  # noqa: F401 (GeminiBusyError is used by api/chat.py)

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "You are G.H.O.S.T., a friendly and helpful AI voice assistant. "
    "Keep answers short and clear, since they will be spoken out loud."
)

MAX_MESSAGE_LENGTH = 2000
FALLBACK_REPLY = "Sorry, I didn't catch that. Please try again."


def system_prompt(instructions: str | None = None) -> str:
    """The base personality plus any extra instructions from the user's settings."""
    if instructions and instructions.strip():
        return f"{SYSTEM_PROMPT}\n\n{instructions.strip()}"
    return SYSTEM_PROMPT


class GhostLLM:
    def __init__(self, client=None, model: str = GEMINI_MODEL,
                 max_length: int = MAX_MESSAGE_LENGTH,
                 max_retries: int = MAX_RETRIES, sleep=time.sleep,
                 fallback_model: str | None = None, thinking_level: str | None = None):
        if client is None:
            from google import genai
            client = genai.Client(
                api_key=GEMINI_API_KEY,
                http_options={"timeout": int(GEMINI_TIMEOUT_SECONDS["chat"] * 1000)},  # milliseconds
            )
        self.client = client
        self.model = model
        self.max_length = max_length
        self.max_retries = max_retries
        self.sleep = sleep  # tests pass a fake so they don't actually wait
        self.fallback_model = fallback_model  # backup model if the main one is overloaded
        self.thinking_level = thinking_level  # "minimal" / "low" = faster replies, None = model default

    def ask(self, message: str, history: list[dict] | None = None,
            instructions: str | None = None) -> str:
        """Validate the user's message, send it to Gemini, and return a clean reply.

        history: earlier messages in this conversation, oldest first, as
        [{"role": "user" | "assistant", "content": "..."}]. Leave it out for a
        one-off question with no memory.
        """

        if not isinstance(message, str):
            raise TypeError("Message must be a string")

        if not message.strip():
            raise ValueError("Message cannot be empty")

        if len(message) > self.max_length:
            raise ValueError(
                f"Message is too long (max {self.max_length} characters)"
            )

        contents = self.build_contents(message.strip(), history)
        response = self.generate_with_retry(contents, instructions)
        return self.clean_reply(response.text)

    def generate_with_retry(self, contents, instructions: str | None = None):
        """Call Gemini, retrying if it's overloaded and switching to the backup model if needed."""

        return call_with_retry(
            lambda model: self._generate(model, contents, system_prompt(instructions)),
            models=[self.model, self.fallback_model],
            max_retries=self.max_retries,
            sleep=self.sleep,
        )

    def _generate(self, model: str, contents, prompt: str):
        """One Gemini call. Asks for less "thinking" so voice replies come back faster."""

        config = {"system_instruction": prompt}
        if self.thinking_level:
            config["thinking_config"] = {"thinking_level": self.thinking_level}

        try:
            return self.client.models.generate_content(model=model, contents=contents, config=config)
        except Exception as e:
            # If this model or SDK doesn't support the thinking setting, send it without
            unsupported = isinstance(e, (TypeError, ValueError)) or (
                getattr(e, "code", None) == 400 and "thinking" in str(e).lower()
            )
            if not (self.thinking_level and unsupported):
                raise
            return self.client.models.generate_content(
                model=model, contents=contents, config={"system_instruction": prompt},
            )

    def build_contents(self, message: str, history: list[dict] | None = None):
        """Turn our history format into Gemini's format and add the new message.

        Our database calls the AI's role "assistant", but Gemini expects "model".
        With no history, the message is sent as a plain string (same as before).
        """

        if not history:
            return message

        contents = []
        for item in history:
            role = "model" if item["role"] == "assistant" else "user"
            contents.append({"role": role, "parts": [{"text": item["content"]}]})

        contents.append({"role": "user", "parts": [{"text": message}]})
        return contents

    def clean_reply(self, text) -> str:
        """Strip markdown and extra whitespace so the reply reads well out loud."""

        if text is None:
            return FALLBACK_REPLY

        if not isinstance(text, str):
            raise TypeError("Reply must be a string")

        text = re.sub(r"[*_#`]", "", text)       # markdown symbols
        text = re.sub(r"\s+", " ", text).strip()  # collapse whitespace/newlines

        return text if text else FALLBACK_REPLY


_default_llm = None


def get_llm() -> GhostLLM:
    """Return the shared GhostLLM. Used as a FastAPI dependency so tests can swap in a fake."""
    global _default_llm
    if _default_llm is None:
        _default_llm = GhostLLM(fallback_model=GEMINI_FALLBACK_MODEL, thinking_level=GEMINI_THINKING_LEVEL)
    return _default_llm


def ask(message: str, history: list[dict] | None = None) -> str:
    """Module-level helper."""
    return get_llm().ask(message, history)