# G.H.O.S.T. - GhostLLM Unit Tests
# Tests ask() and clean_reply() using pytest.
# Gemini is replaced with a fake client so tests run offline and cost nothing.

import pytest
from backend.llm import GhostLLM, FALLBACK_REPLY


class FakeResponse:
    def __init__(self, text):
        self.text = text


class FakeModels:
    def __init__(self, reply_text):
        self.reply_text = reply_text
        self.calls = []

    def generate_content(self, model, contents, config):
        self.calls.append(contents)
        return FakeResponse(self.reply_text)


class FakeClient:
    def __init__(self, reply_text="Hello, Guardian."):
        self.models = FakeModels(reply_text)


def make_llm(reply_text="Hello, Guardian."):
    return GhostLLM(client=FakeClient(reply_text), model="test-model")


class TestAsk:

    # TC1: input is not a string
    @pytest.mark.parametrize("bad_input", [None, 123, 4.5, ["hi"], {"msg": "hi"}])
    def test_ask_non_string_raises(self, bad_input):
        llm = make_llm()
        with pytest.raises(TypeError, match="Message must be a string"):
            llm.ask(bad_input)

    # TC2: empty or whitespace-only string
    @pytest.mark.parametrize("bad_input", ["", "   ", "\n\t"])
    def test_ask_empty_raises(self, bad_input):
        llm = make_llm()
        with pytest.raises(ValueError, match="Message cannot be empty"):
            llm.ask(bad_input)

    # TC3: message longer than the limit (input overflow)
    @pytest.mark.parametrize("length", [2001, 10000])
    def test_ask_too_long_raises(self, length):
        llm = make_llm()
        with pytest.raises(ValueError, match=r"Message is too long \(max 2000 characters\)"):
            llm.ask("a" * length)

    # TC4: valid messages, including boundary lengths 1 and 2000
    @pytest.mark.parametrize("message", ["Hi", "What time is it?", "a", "a" * 2000],
                             ids=["short", "question", "1 char", "2000 chars"])
    def test_ask_valid_returns_reply(self, message):
        llm = make_llm("Hello, Guardian.")
        assert llm.ask(message) == "Hello, Guardian."

    # TC5: same message repeated many times
    def test_ask_repeated_input(self):
        llm = make_llm("Hello, Guardian.")
        for _ in range(100):
            assert llm.ask("Hello") == "Hello, Guardian."
        assert len(llm.client.models.calls) == 100

    # TC6: Gemini returns nothing -> fallback reply
    def test_ask_empty_model_reply_uses_fallback(self):
        llm = make_llm(None)
        assert llm.ask("Hello") == FALLBACK_REPLY


class TestCleanReply:

    # TC7: markdown symbols removed
    @pytest.mark.parametrize("raw, expected", [
        ("**Hello** there", "Hello there"),
        ("# Weather", "Weather"),
        ("Run `pip install`", "Run pip install"),
        ("_Sure_ thing", "Sure thing"),
    ])
    def test_clean_removes_markdown(self, raw, expected):
        assert make_llm().clean_reply(raw) == expected

    # TC8: extra spaces and newlines collapsed
    @pytest.mark.parametrize("raw, expected", [
        ("Hello\nworld", "Hello world"),
        ("  lots   of   space  ", "lots of space"),
        ("Line one\n\n\nLine two", "Line one Line two"),
    ])
    def test_clean_collapses_whitespace(self, raw, expected):
        assert make_llm().clean_reply(raw) == expected

    # TC9: None, empty, or only markdown -> fallback
    @pytest.mark.parametrize("raw", [None, "", "   ", "***", "# ##"])
    def test_clean_empty_returns_fallback(self, raw):
        assert make_llm().clean_reply(raw) == FALLBACK_REPLY

    # TC10: non-string reply
    @pytest.mark.parametrize("raw", [123, ["hi"], {"text": "hi"}])
    def test_clean_non_string_raises(self, raw):
        with pytest.raises(TypeError, match="Reply must be a string"):
            make_llm().clean_reply(raw)

    # TC11: already clean text unchanged
    def test_clean_plain_text_unchanged(self):
        assert make_llm().clean_reply("It is 72 degrees today.") == "It is 72 degrees today."


# ---------------------------------------------------------------------------
# Retry when Gemini is temporarily overloaded
# ---------------------------------------------------------------------------

from backend.llm import GeminiBusyError


class FakeGeminiError(Exception):
    def __init__(self, code):
        super().__init__(f"{code} error")
        self.code = code


class FlakyModels:
    """Raises the given errors in order, then succeeds."""

    def __init__(self, errors):
        self.errors = list(errors)
        self.calls = 0

    def generate_content(self, model, contents, config):
        self.calls += 1
        if self.errors:
            raise self.errors.pop(0)
        return FakeResponse("Back online.")


class FlakyClient:
    def __init__(self, errors):
        self.models = FlakyModels(errors)


def make_flaky_llm(errors):
    waits = []
    client = FlakyClient(errors)
    llm = GhostLLM(client=client, model="test-model", sleep=waits.append)
    return llm, client, waits


class TestRetry:

    def test_retries_after_503_then_succeeds(self):
        llm, client, waits = make_flaky_llm([FakeGeminiError(503)])
        assert llm.ask("Hello") == "Back online."
        assert client.models.calls == 2
        assert waits == [1]

    def test_gives_up_after_max_retries(self):
        llm, client, waits = make_flaky_llm([FakeGeminiError(503)] * 5)
        with pytest.raises(GeminiBusyError):
            llm.ask("Hello")
        assert client.models.calls == 3
        assert waits == [1, 3]

    @pytest.mark.parametrize("code", [400, 401, 403, 429])
    def test_does_not_retry_other_errors(self, code):
        llm, client, waits = make_flaky_llm([FakeGeminiError(code)])
        with pytest.raises(FakeGeminiError):
            llm.ask("Hello")
        assert client.models.calls == 1
        assert waits == []


# ---------------------------------------------------------------------------
# Backup model when the main one is overloaded or rate limited
# ---------------------------------------------------------------------------

class ModelTrackingModels(FlakyModels):
    def __init__(self, errors):
        super().__init__(errors)
        self.models_used = []

    def generate_content(self, model, contents, config):
        self.models_used.append(model)
        return super().generate_content(model, contents, config)


class TestBackupModel:

    def make(self, errors):
        client = FlakyClient(errors)
        client.models = ModelTrackingModels(errors)
        llm = GhostLLM(client=client, model="main", fallback_model="backup", sleep=lambda s: None)
        return llm, client

    def test_switches_to_backup_after_retries(self):
        llm, client = self.make([FakeGeminiError(503)] * 3)
        assert llm.ask("Hello") == "Back online."
        assert client.models.models_used == ["main", "main", "main", "backup"]

    def test_rate_limit_switches_immediately(self):
        llm, client = self.make([FakeGeminiError(429)])
        assert llm.ask("Hello") == "Back online."
        assert client.models.models_used == ["main", "backup"]

    def test_busy_everywhere_raises_busy_error(self):
        llm, client = self.make([FakeGeminiError(503)] * 10)
        with pytest.raises(GeminiBusyError):
            llm.ask("Hello")
        assert client.models.models_used == ["main"] * 3 + ["backup"] * 3

    def test_bad_request_is_not_retried_on_backup(self):
        llm, client = self.make([FakeGeminiError(400)])
        with pytest.raises(FakeGeminiError):
            llm.ask("Hello")
        assert client.models.models_used == ["main"]


# ---------------------------------------------------------------------------
# Faster replies: less "thinking"
# ---------------------------------------------------------------------------

class ConfigRecordingModels:
    def __init__(self, errors=None):
        self.errors = list(errors or [])
        self.configs = []

    def generate_content(self, model, contents, config):
        self.configs.append(config)
        if self.errors:
            raise self.errors.pop(0)
        return FakeResponse("Quick reply.")


class ConfigRecordingClient:
    def __init__(self, errors=None):
        self.models = ConfigRecordingModels(errors)


class TestThinkingLevel:

    def test_sends_thinking_level(self):
        client = ConfigRecordingClient()
        GhostLLM(client=client, model="m", thinking_level="low").ask("Hi")
        assert client.models.configs[0]["thinking_config"] == {"thinking_level": "low"}

    def test_no_thinking_setting_by_default(self):
        client = ConfigRecordingClient()
        GhostLLM(client=client, model="m").ask("Hi")
        assert "thinking_config" not in client.models.configs[0]

    def test_unsupported_thinking_falls_back_to_plain_request(self):
        client = ConfigRecordingClient(errors=[FakeGeminiError(400)])
        client.models.errors[0].args = ("400 thinking_level is not supported for this model",)
        assert GhostLLM(client=client, model="m", thinking_level="low").ask("Hi") == "Quick reply."
        assert "thinking_config" not in client.models.configs[1]

    def test_other_bad_requests_are_not_retried(self):
        client = ConfigRecordingClient(errors=[FakeGeminiError(400)])
        with pytest.raises(FakeGeminiError):
            GhostLLM(client=client, model="m", thinking_level="low").ask("Hi")
        assert len(client.models.configs) == 1


class TestGatewayTimeout:

    def test_504_switches_to_backup_without_waiting(self):
        client = FlakyClient([FakeGeminiError(504)])
        client.models = ModelTrackingModels([FakeGeminiError(504)])
        waits = []
        llm = GhostLLM(client=client, model="main", fallback_model="backup", sleep=waits.append)
        assert llm.ask("Hello") == "Back online."
        assert client.models.models_used == ["main", "backup"]
        assert waits == []

    def test_504_with_no_backup_raises_busy(self):
        llm, client, waits = make_flaky_llm([FakeGeminiError(504)])
        with pytest.raises(GeminiBusyError):
            llm.ask("Hello")
        assert client.models.calls == 1