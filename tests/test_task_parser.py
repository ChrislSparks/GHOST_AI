# Tests for the task parser.
# Uses pytest.

from backend.commands.tasks import parse_task

# Tests that a weather request is correctly parsed into a task with the right action and parameters
def test_weather_request_becomes_task():
    task = parse_task("Hi GHOST, please tell me the weather in Los Angeles")

    assert task["action"] == "get_weather"
    assert task["parameters"] == {"location": "Los Angeles", "units": "fahrenheit"}
    assert task["title"] == "Search Weather (Los Angeles)"

# Tests that a weather request with trailing filler words still parses the location correctly
def test_weather_location_drops_trailing_filler_words():
    task = parse_task("What's the weather like in Seattle, Washington today?")

    assert task["parameters"]["location"] == "Seattle, Washington"

# Test that weather units can be specified as celsius and are parsed correctly
def test_weather_units_can_be_celsius():
    task = parse_task("weather in Paris in celsius")

    assert task["parameters"] == {"location": "Paris", "units": "celsius"}

# Tests that a weather request with no location prompts for a city
def test_weather_without_location_asks_for_one():
    result = parse_task("What's the weather?")

    assert "Which city" in result["error"]

# Tests that a casual comment about the weather does not become a task
def test_casual_weather_comment_is_not_a_task():
    assert parse_task("The weather is nice today") is None

# Tests that a time request is correctly parsed into a task with the right action
def test_time_request_becomes_task():
    task = parse_task("what time is it?")

    assert task["action"] == "get_time"

# Tests that a request to list tasks is correctly parsed into a task with the right action
def test_task_list_request():
    result = parse_task("Please give me a list of all my current tasks and their statuses")

    assert result == {"list_tasks": True}

# Tests that a request to summarize is correctly parsed
def test_summarize_uses_current_conversation():
    task = parse_task("summarize this conversation", conversation_id=5)

    assert task["action"] == "summarize_conversation"
    assert task["parameters"] == {"conversation_id": 5}

# Tests that a request to summarize without an explicit conversation is parsed correctly
def test_summarize_without_a_conversation_asks_to_chat_first():
    result = parse_task("summarize this conversation")

    assert "isn't a conversation" in result["error"]

# Tests that a request to export an explicit conversation is parsed correctly
def test_export_with_explicit_conversation_number():
    task = parse_task("export conversation 3", conversation_id=5)

    assert task["action"] == "export_conversation"
    assert task["parameters"] == {"conversation_id": 3}

# Tests that a normal chat message that is not a task request returns None
def test_normal_chat_is_not_a_task():
    assert parse_task("Tell me a joke") is None