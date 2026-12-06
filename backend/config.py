import os
from dotenv import load_dotenv

load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
# Chat model. Flash-Lite answers in about 1 second and is rarely overloaded;
# the bigger Flash model is the backup below.
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")

# How much Gemini "thinks" before replying: minimal, low, medium, high (empty = model default).
# Lower is faster; "low" is plenty for a voice assistant.
GEMINI_THINKING_LEVEL = os.getenv("GEMINI_THINKING_LEVEL", "low") or None

# Give up on a Gemini call after this many seconds and try the backup model instead
GEMINI_TIMEOUT_SECONDS = {
    "transcribe": float(os.getenv("GEMINI_TRANSCRIBE_TIMEOUT", "12")),
    "chat": float(os.getenv("GEMINI_CHAT_TIMEOUT", "25")),
    "speech": float(os.getenv("GEMINI_SPEECH_TIMEOUT", "20")),
}

# Backup model used when the main one is overloaded or out of free-tier quota
GEMINI_FALLBACK_MODEL = os.getenv("GEMINI_FALLBACK_MODEL", "gemini-3.5-flash")

# Speech-to-text: Flash-Lite is fast and handles transcription well
GEMINI_STT_MODEL = os.getenv("GEMINI_STT_MODEL", "gemini-3.5-flash-lite")

# Voice (text-to-speech). Voices: Puck (upbeat), Achird (friendly), Zephyr (bright), Kore (firm), ...
# Flash-Lite TTS starts speaking about a second sooner than Flash TTS
GEMINI_TTS_MODEL = os.getenv("GEMINI_TTS_MODEL", "gemini-3.8-flash-lite-tts")
GEMINI_TTS_FALLBACK_MODEL = os.getenv("GEMINI_TTS_FALLBACK_MODEL", "gemini-3.8-flash-tts")
GHOST_VOICE = os.getenv("GHOST_VOICE", "Puck")