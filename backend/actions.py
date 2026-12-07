# Actions the AI can perform when a task runs.

import json
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from backend.db.crud import DatabaseService
from backend.gemini_retry import GeminiBusyError
from backend.llm import get_llm

EXPORT_DIR = Path(__file__).resolve().parent.parent / "exports"
WEATHER_TIMEOUT_SECONDS = 10

WEATHER_CODES = {
    0: "clear sky", 1: "mostly clear", 2: "partly cloudy", 3: "overcast",
    45: "foggy", 48: "foggy",
    51: "light drizzle", 53: "drizzle", 55: "heavy drizzle",
    56: "freezing drizzle", 57: "freezing drizzle",
    61: "light rain", 63: "rain", 65: "heavy rain",
    66: "freezing rain", 67: "freezing rain",
    71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains",
    80: "light rain showers", 81: "rain showers", 82: "heavy rain showers",
    85: "snow showers", 86: "heavy snow showers",
    95: "thunderstorms", 96: "thunderstorms with hail", 99: "thunderstorms with hail",
}

# Helper function to get the current UTC time without timezone information
def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)

# Helper function to require a parameter from a dictionary, raising a ValueError if the parameter is missing or empty.
def _require(params: dict, name: str) -> str:
    value = params.get(name)
    if value is None or not str(value).strip():
        raise ValueError(f"Missing required parameter: {name}")
    return str(value).strip()

# Helper function to require an integer parameter from a dictionary, raising a ValueError if the parameter is missing or not a whole number.
def _require_int(params: dict, name: str) -> int:
    try:
        return int(_require(params, name))
    except ValueError:
        raise ValueError(f"{name} must be a whole number.") from None

# Helper function to test AI responses with a prompt and optional instructions, raising a ValueError if the AI is busy.
def _ask_llm(prompt: str, instructions: str | None = None) -> str:
    try:
        return get_llm().ask(prompt, instructions=instructions)
    except GeminiBusyError:
        raise ValueError("The AI is currently busy. Please try again later.")

# Helper function to load messages from a conversation, raising errors if the conversation doesn't exist or has no messages.
def _load_messages(service: DatabaseService, conversation_id: int):
    if service.get_conversation(conversation_id) is None:
        raise ValueError(f"Conversation {conversation_id} does not exist.")
    messages = service.get_messages(conversation_id)
    if not messages:
        raise ValueError("That conversation has no messages.")
    return messages

# Helper function to generate a transcript from a list of messages, formatting each message with the speaker's role and content.
def _transcript(messages) -> str:
    lines = []
    for message in messages:
        speaker = "User" if message.role == "user" else "Assistant"
        lines.append(f"{speaker}: {message.content}")
    return "\n".join(lines)

# Fetches JSON data from a given URL with error handling for network issues and JSON decoding errors.
def _fetch_json(url: str) -> dict:
    try:
        with urllib.request.urlopen(url, timeout=WEATHER_TIMEOUT_SECONDS) as response:
            return json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
        raise ValueError("The weather service could not be reached. Please try again.") from None

    