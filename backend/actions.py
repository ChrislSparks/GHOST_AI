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

# ACTIONS:

# Action to get the current time in a specified timezone, returning a formatted string with the time and date.
def get_time(params: dict, service: DatabaseService) -> str:
    timezone_name = params.get("timezone")
    if timezone_name:
        try:
            now = datetime.now(ZoneInfo(str(timezone_name)))
        except ZoneInfoNotFoundError:
            raise ValueError(f"Unknown time zone: {timezone_name}") from None
    else:
        now = datetime.now()
    return f"It's {now.strftime('%I:%M %p').lstrip('0')} on {now:%A, %B} {now.day}."

# Action to get the current weather for a specified location and units (Fahrenheit or Celsius), returning a formatted string with the weather description, temperature, and wind speed.
def get_weather(params: dict, service: DatabaseService) -> str:
    location = _require(params, "location")
    units = str(params.get("units") or "fahrenheit").strip().lower()
    if units not in ("fahrenheit", "celsius"):
        raise ValueError("units must be 'fahrenheit' or 'celsius'.")

    # The place search only matches city names, so "Los Angeles, California" becomes "Los Angeles"
    city = location.split(",")[0].strip()
    geo_query = urllib.parse.urlencode({"name": city, "count": 1, "language": "en", "format": "json"})
    results = _fetch_json(f"https://geocoding-api.open-meteo.com/v1/search?{geo_query}").get("results")
    if not results:
        raise ValueError(f"Could not find a place called '{location}'.")
    place = results[0]

    wind_unit = "mph" if units == "fahrenheit" else "kmh"
    forecast_query = urllib.parse.urlencode({
        "latitude": place["latitude"],
        "longitude": place["longitude"],
        "current": "temperature_2m,weather_code,wind_speed_10m",
        "temperature_unit": units,
        "wind_speed_unit": wind_unit,
    })
    current = _fetch_json(f"https://api.open-meteo.com/v1/forecast?{forecast_query}").get("current")
    if not current or current.get("temperature_2m") is None:
        raise ValueError("The weather service returned no current conditions.")

    description = WEATHER_CODES.get(current.get("weather_code"), "unsettled weather")
    degrees = "°F" if units == "fahrenheit" else "°C"
    wind_label = "mph" if units == "fahrenheit" else "km/h"
    name = place.get("name", city)
    if place.get("admin1"):
        name += f", {place['admin1']}"
    return (
        f"{name}: {description}, {round(current['temperature_2m'])}{degrees}, "
        f"wind {round(current.get('wind_speed_10m') or 0)} {wind_label}."
    )

# Action to summarize a conversation by retrieving its messages, generating a transcript, and asking the AI to summarize it in three sentences or fewer.
def summarize_conversation(params: dict, service: DatabaseService) -> str:
    conversation_id = _require_int(params, "conversation_id")
    messages = _load_messages(service, conversation_id)

    instruction = "Summarize this conversation in three sentences or fewer.\n\n"
    # The AI service limits message length, so keep only the most recent part if needed
    room = get_llm().max_length - len(instruction)
    transcript = _transcript(messages)
    if len(transcript) > room:
        transcript = transcript[-room:]

    return _ask_llm(instruction + transcript)

# Action to draft text based on a request and optional tone, asking the AI to write the full text rather than a short spoken answer.
def draft_text(params: dict, service: DatabaseService) -> str:
    request = _require(params, "request")
    tone = str(params.get("tone") or "").strip()

    prompt = f"Write the following: {request}"
    if tone:
        prompt += f"\nTone: {tone}"

    instructions = "For this request, write the full text that was asked for, not a short spoken answer."
    return _ask_llm(prompt, instructions)

# Action to export a conversation to a text file, saving it in the exports directory and returning the file name.
def export_conversation(params: dict, service: DatabaseService) -> str:
    conversation_id = _require_int(params, "conversation_id")
    messages = _load_messages(service, conversation_id)
    conversation = service.get_conversation(conversation_id)

    EXPORT_DIR.mkdir(exist_ok=True)
    path = EXPORT_DIR / f"conversation-{conversation_id}.txt"
    path.write_text(f"{conversation.title}\n\n{_transcript(messages)}\n", encoding="utf-8")
    return f"Exported {len(messages)} messages to {path.name}"

# Action to clean up old conversations that haven't been active for a specified number of days, requiring confirmation from the user before deletion.
def cleanup_old_conversations(params: dict, service: DatabaseService) -> str:
    days = _require_int(params, "days")
    if days < 1:
        raise ValueError("days must be 1 or more.")
    if str(params.get("confirm")).strip().lower() not in ("true", "yes"):
        raise ValueError("Deleting conversations is permanent. Ask the user to confirm, then set confirm to true.")

    cutoff = _utc_now() - timedelta(days=days)
    old = [row for row in service.list_conversations() if row["last_activity"] < cutoff]
    for row in old:
        service.delete_conversation(row["conversation"].id)

    if not old:
        return f"No conversations were older than {days} days."
    return f"Deleted {len(old)} conversation{'s' if len(old) != 1 else ''} older than {days} days."

ACTIONS = {
    "get_time": get_time,
    "get_weather": get_weather,
    "summarize_conversation": summarize_conversation,
    "draft_text": draft_text,
    "export_conversation": export_conversation,
    "cleanup_old_conversations": cleanup_old_conversations,
}