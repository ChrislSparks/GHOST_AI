# G.H.O.S.T. - Speech to Text
# Turns recorded audio from the browser into text using Gemini (works in any browser).

import time

from backend.config import GEMINI_API_KEY, GEMINI_TIMEOUT_SECONDS, GEMINI_FALLBACK_MODEL, GEMINI_STT_MODEL
from backend.gemini_retry import MAX_RETRIES, call_with_retry

MAX_AUDIO_BYTES = 10 * 1024 * 1024  # 10 MB, about 5 minutes of 16 kHz WAV

TRANSCRIBE_PROMPT = (
    "Transcribe exactly what the speaker says in this audio. "
    "Return only the spoken words, with normal punctuation. "
    "If there is no clear speech, return an empty response."
)

FAST_CONFIG = {"thinking_config": {"thinking_level": "minimal"}}


class SpeechToText:
    def __init__(self, client=None, model: str = GEMINI_STT_MODEL, fallback_model: str | None = None,
                 max_retries: int = MAX_RETRIES, sleep=time.sleep):
        if client is None:
            from google import genai
            client = genai.Client(
                api_key=GEMINI_API_KEY,
                http_options={"timeout": int(GEMINI_TIMEOUT_SECONDS["transcribe"] * 1000)},  # milliseconds
            )
        self.client = client
        self.model = model
        self.fallback_model = fallback_model  # backup if the main model is overloaded
        self.max_retries = max_retries
        self.sleep = sleep

    def transcribe(self, audio: bytes, mime_type: str = "audio/wav") -> str:
        """Return the words spoken in the audio, or "" if nothing was understood."""

        if not isinstance(audio, (bytes, bytearray)) or len(audio) == 0:
            raise ValueError("No audio received")

        if len(audio) > MAX_AUDIO_BYTES:
            raise ValueError("Audio is too long")

        contents = [{
            "role": "user",
            "parts": [
                {"inline_data": {"mime_type": mime_type, "data": bytes(audio)}},
                {"text": TRANSCRIBE_PROMPT},
            ],
        }]

        response = call_with_retry(
            lambda model: self._generate(model, contents),
            models=[self.model, self.fallback_model],
            max_retries=self.max_retries,
            sleep=self.sleep,
        )
        return (response.text or "").strip()

    def _generate(self, model: str, contents):
        # Transcribing doesn't need reasoning, so ask the model to skip its "thinking"
        # step, which makes it much faster. If the model or SDK doesn't support the
        # setting, send the request without it.
        try:
            return self.client.models.generate_content(model=model, contents=contents, config=FAST_CONFIG)
        except Exception as e:
            if not isinstance(e, (TypeError, ValueError)) and getattr(e, "code", None) != 400:
                raise
            return self.client.models.generate_content(model=model, contents=contents)


_default_stt = None


def get_stt() -> SpeechToText:
    """Shared instance, used as a FastAPI dependency so tests can swap in a fake."""
    global _default_stt
    if _default_stt is None:
        _default_stt = SpeechToText(fallback_model=GEMINI_FALLBACK_MODEL)
    return _default_stt