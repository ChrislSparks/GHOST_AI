"""Task command parsing for text and voice input."""

import re

# Words that mean the user wants to know about a task they asked for earlier
LIST_WORDS = r"\b(list|show|give|see|what|which|status|statuses|current|running|pending|finished|completed|done)\b"

# Words that make a request out of a sentence that mentions the weather
REQUEST_WORDS = r"\b(what|what's|whats|how|how's|hows|tell|check|get|show|give|find|look)\b"

# Extra words people add to the end of a location ("Los Angeles today, please")
FILLER_ENDINGS = re.compile(
    r"(?:\s+(?:please|today|tonight|right now|now|currently|thanks|thank you))+$",
    re.IGNORECASE,
)

TIME_PATTERN = re.compile(
    r"\bwhat(?:'s| is)?\s+the\s+(?:current\s+)?time\b"
    r"|\bwhat\s+time\s+is\s+it\b"
    r"|\b(?:tell|give)\s+me\s+the\s+(?:current\s+)?time\b",
    re.IGNORECASE,
)

# Parses a text string to determine if it is a weather task request, returning the action and parameters if so.
def _parse_weather(text: str):
    units = "fahrenheit"
    units_pattern = r"(?:\s+(?:in|using|with))?\s+(celsius|fahrenheit)\b"
    units_match = re.search(units_pattern, text, re.IGNORECASE)
    if units_match:
        units = units_match.group(1).lower()
        text = re.sub(units_pattern, "", text, flags=re.IGNORECASE)

    weather = re.search(r"\bweather\b", text, re.IGNORECASE)
    if not weather:
        return None

    location = ""
    location_match = re.search(r"\b(?:in|for|at)\s+(.+)$", text[weather.end():], re.IGNORECASE)
    if location_match:
        location = re.sub(r"[?.!,;]+$", "", location_match.group(1).strip())
        location = FILLER_ENDINGS.sub("", location)
        location = re.sub(r"[?.!,;]+$", "", location).strip()[:100]

    if not location:
        if re.search(REQUEST_WORDS, text, re.IGNORECASE):
            return {
                "error": (
                    "Which city should I check the weather for? "
                    "For example: 'what's the weather in Los Angeles?'"
                )
            }
        return None

    return {
        "title": f"Search Weather ({location})",
        "action": "get_weather",
        "parameters": {"location": location, "units": units},
    }


# Parses a text string to determine if it is a summarization task request
def _parse_conversation_task(text: str, conversation_id: int | None):
    match = re.search(
        r"\b(summarize|summarise|export)\b.*?\bconversation\b(?:\s+#?(\d+))?",
        text,
        re.IGNORECASE,
    )
    if not match:
        return None

    verb = match.group(1).lower()
    if match.group(2):
        target_id = int(match.group(2))
    elif conversation_id is not None:
        target_id = conversation_id
    else:
        return {"error": f"There isn't a conversation to {verb} yet. Send a few messages first."}

    if verb == "export":
        return {
            "title": "Export Conversation",
            "action": "export_conversation",
            "parameters": {"conversation_id": target_id},
        }
    return {
        "title": "Summarize Conversation",
        "action": "summarize_conversation",
        "parameters": {"conversation_id": target_id},
    }

# Parses a text string into a task request
def parse_task(text: str, conversation_id: int | None = None):
    """
    Parse common task requests.

    Returns one of:
        {"list_tasks": True}                                  the user wants their task list
        {"title": ..., "action": ..., "parameters": {...}}    a task to start
        {"error": "..."}                                      a task request that needs more info
        None                                                  not a task request (send it to the AI)

    Examples:
        Tell me the weather in Los Angeles
        What time is it?
        Summarize this conversation
        Please give me a list of all my current tasks and their statuses
    """

    original = text.strip()

    # Asking about tasks: needs the word "task(s)" plus a listing word
    if re.search(r"\btasks?\b", original, re.IGNORECASE) and re.search(LIST_WORDS, original, re.IGNORECASE):
        return {"list_tasks": True}

    conversation_task = _parse_conversation_task(original, conversation_id)
    if conversation_task is not None:
        return conversation_task

    weather_task = _parse_weather(original)
    if weather_task is not None:
        return weather_task

    if TIME_PATTERN.search(original):
        return {"title": "Check Time", "action": "get_time", "parameters": {}}

    return None

TASK_LIST_LIMIT = 10

# Cuts long text (like a summary) so the task list stays readable
def _shorten(text: str, max_length: int = 200) -> str:
    text = text.strip()
    return text if len(text) <= max_length else text[: max_length - 3].rstrip() + "..."

# Turns a list of tasks into a reply for the chat, showing the most recent first and limiting the number of tasks shown.
def describe_tasks(tasks: list, limit: int = TASK_LIST_LIMIT) -> str:
    if not tasks:
        return "You don't have any tasks yet. Try asking me for the weather in your city."

    lines = []
    for number, task in enumerate(tasks[:limit], start=1):
        line = f"{number}. {task.title}: {task.status.replace('_', ' ')}"
        if task.status == "completed" and task.result:
            line += f". {_shorten(task.result)}"
        elif task.status == "failed" and task.failure_reason:
            line += f". {_shorten(task.failure_reason)}"
        lines.append(line)

    if len(tasks) > limit:
        heading = f"Here are your {limit} most recent tasks:"
    else:
        heading = "Here are your tasks:"
    return heading + "\n" + "\n".join(lines)

# Returns a chat message describing the outcome of a task (started, completed, or failed).
def describe_task_outcome(task) -> str:
    """The chat message for a task: started, completed, or failed."""

    if task.status == "completed":
        text = f"Task completed: {task.title}."
        if task.result:
            text += f" {task.result}"
        return text

    if task.status == "failed":
        text = f"Task failed: {task.title}."
        if task.failure_reason:
            text += f" {task.failure_reason}"
        return text

    return f"Got it! Task started: {task.title}."