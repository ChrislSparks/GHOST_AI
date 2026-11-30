# G.H.O.S.T. - LLM Service
# Sends user messages to Google Gemini and prepares replies to be spoken aloud.

import logging
import re
import time

from backend.config import GEMINI_API_KEY, GEMINI_MODEL

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "You are G.H.O.S.T., a friendly and helpful AI voice assistant. "
    "Keep answers short and clear, since they will be spoken out loud."
)

MAX_MESSAGE_LENGTH = 2000
FALLBACK_REPLY = "Sorry, I didn't catch that. Please try again."

# Gemini error codes that usually go away if you wait a moment
# (500 internal error, 503 "high demand", 504 timeout)
RETRYABLE_CODES = {500, 503, 504}
MAX_RETRIES = 2              # tries after the first one, so 3 attempts total
RETRY_DELAYS = (1, 3)        # seconds to wait before retry 1 and retry 2


class GeminiBusyError(Exception):
    """Gemini stayed overloaded after every retry."""


class GhostLLM:
    def __init__(self, client=None, model: str = GEMINI_MODEL,
                 max_length: int = MAX_MESSAGE_LENGTH,
                 max_retries: int = MAX_RETRIES, sleep=time.sleep):
        if client is None:
            from google import genai
            client = genai.Client(api_key=GEMINI_API_KEY)
        self.client = client
        self.model = model
        self.max_length = max_length
        self.max_retries = max_retries
        self.sleep = sleep  # tests pass a fake so they don't actually wait

    def ask(self, message: str, history: list[dict] | None = None) -> str:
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
        response = self.generate_with_retry(contents)
        return self.clean_reply(response.text)

    def generate_with_retry(self, contents):
        """Call Gemini, retrying a couple of times if it's temporarily overloaded."""

        for attempt in range(self.max_retries + 1):
            try:
                return self.client.models.generate_content(
                    model=self.model,
                    contents=contents,
                    config={"system_instruction": SYSTEM_PROMPT},
                )
            except Exception as e:
                code = getattr(e, "code", None)
                if code not in RETRYABLE_CODES:
                    raise  # real problem (bad key, bad request): don't retry
                if attempt == self.max_retries:
                    raise GeminiBusyError(str(e)) from e

                delay = RETRY_DELAYS[min(attempt, len(RETRY_DELAYS) - 1)]
                logger.warning("Gemini returned %s, retrying in %ss (attempt %s)",
                               code, delay, attempt + 1)
                self.sleep(delay)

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
        _default_llm = GhostLLM()
    return _default_llm


def ask(message: str, history: list[dict] | None = None) -> str:
    """Module-level helper."""
    return get_llm().ask(message, history)
