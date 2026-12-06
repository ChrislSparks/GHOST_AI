# G.H.O.S.T. - Text to Speech
# Turns G.H.O.S.T.'s reply into natural-sounding speech with Gemini TTS.
# Returns WAV audio the browser can play (and add effects to).

import base64
import re
import struct
import time

from backend.config import GEMINI_API_KEY, GEMINI_TIMEOUT_SECONDS, GEMINI_TTS_FALLBACK_MODEL, GEMINI_TTS_MODEL, GHOST_VOICE
from backend.gemini_retry import MAX_RETRIES, call_with_retry

MAX_SPEECH_LENGTH = 1500

# How G.H.O.S.T. should sound. The TTS model follows this like a director's note.
VOICE_STYLE = "friendly, curious and upbeat, quick and warm, like a small helpful AI companion"


class TextToSpeech:
    def __init__(self, client=None, model: str = GEMINI_TTS_MODEL, voice: str = GHOST_VOICE,
                 fallback_model: str | None = None, max_retries: int = MAX_RETRIES, sleep=time.sleep):
        if client is None:
            from google import genai
            client = genai.Client(
                api_key=GEMINI_API_KEY,
                http_options={"timeout": int(GEMINI_TIMEOUT_SECONDS["speech"] * 1000)},  # milliseconds
            )
        self.client = client
        self.model = model
        self.voice = voice
        self.fallback_model = fallback_model  # backup if the main model is overloaded
        self.max_retries = max_retries
        self.sleep = sleep

    def synthesize(self, text: str, voice: str | None = None) -> bytes:
        """Return WAV audio of G.H.O.S.T. saying the text."""

        if not isinstance(text, str) or not text.strip():
            raise ValueError("Text cannot be empty")

        text = for_speech(text.strip())[:MAX_SPEECH_LENGTH]

        response = call_with_retry(
            lambda model: self._generate(model, text, voice or self.voice),
            models=[self.model, self.fallback_model],
            max_retries=self.max_retries,
            sleep=self.sleep,
        )

        part = response.candidates[0].content.parts[0].inline_data
        data = part.data
        if isinstance(data, str):  # some SDK versions return base64 text
            data = base64.b64decode(data)
        return to_wav(data, part.mime_type or "")

    def _generate(self, model: str, text: str, voice: str):
        try:
            return self._generate_new_schema(model, text, voice)
        except Exception as e:
            # Older SDKs reject the new format locally (TypeError/ValueError) and older
            # TTS models reject it with a 400. Either way, retry with the older format.
            if not isinstance(e, (TypeError, ValueError)) and getattr(e, "code", None) != 400:
                raise
            return self._generate_old_schema(model, text, voice)

    # Gemini 3.8 TTS format: voice in voice_config.voice, style as speech_metadata
    def _generate_new_schema(self, model: str, text: str, voice: str):
        return self.client.models.generate_content(
            model=model,
            contents=[{
                "role": "user",
                "parts": [{"text": text, "speech_metadata": {"style": VOICE_STYLE}}],
            }],
            config={
                "response_modalities": ["AUDIO"],
                "speech_config": {"voice_config": {"voice": voice}},
            },
        )

    # Gemini 2.5 / 3.1 TTS format: prebuilt_voice_config, style written into the prompt
    def _generate_old_schema(self, model: str, text: str, voice: str):
        return self.client.models.generate_content(
            model=model,
            contents=f"Say this in a {VOICE_STYLE} voice: {text}",
            config={
                "response_modalities": ["AUDIO"],
                "speech_config": {
                    "voice_config": {"prebuilt_voice_config": {"voice_name": voice}}
                },
            },
        )


# "G.H.O.S.T." or "GHOST" -> "Ghost", so it's spoken as a word instead of spelled out
_NAME = re.compile(r"\bG\.?H\.?O\.?S\.?T\b\.?")


def for_speech(text: str) -> str:
    """Adjust text so it sounds right out loud (the on-screen text is unchanged)."""

    def replace(match):
        # Keep a sentence-ending period ("I'm G.H.O.S.T. How can I help?")
        rest = text[match.end():].lstrip()
        ends_sentence = match.group(0).endswith(".") and (not rest or rest[0].isupper())
        return "Ghost." if ends_sentence else "Ghost"

    return _NAME.sub(replace, text)


def to_wav(data: bytes, mime_type: str = "") -> bytes:
    """Gemini returns either a finished WAV file or raw 16-bit PCM. Always return WAV."""

    if data[:4] == b"RIFF":
        return data

    rate_match = re.search(r"rate=(\d+)", mime_type)
    sample_rate = int(rate_match.group(1)) if rate_match else 24000
    return pcm_to_wav(data, sample_rate)


def pcm_to_wav(pcm: bytes, sample_rate: int = 24000, channels: int = 1, sample_width: int = 2) -> bytes:
    """Wrap raw PCM samples in a WAV header."""

    byte_rate = sample_rate * channels * sample_width
    header = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF", 36 + len(pcm), b"WAVE",
        b"fmt ", 16, 1, channels, sample_rate, byte_rate, channels * sample_width, sample_width * 8,
        b"data", len(pcm),
    )
    return header + pcm


_default_tts = None


def get_tts() -> TextToSpeech:
    """Shared instance, used as a FastAPI dependency so tests can swap in a fake."""
    global _default_tts
    if _default_tts is None:
        _default_tts = TextToSpeech(fallback_model=GEMINI_TTS_FALLBACK_MODEL)
    return _default_tts