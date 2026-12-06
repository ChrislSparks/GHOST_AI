# G.H.O.S.T. - Settings Tests (API, personality instructions, and settings applied to chat)

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.core.personality import LENGTHS, STYLES, VOICES, build_instructions
from backend.db import models  # noqa: F401 (registers the tables)
from backend.db.database import Base, get_db
from backend.llm import SYSTEM_PROMPT, GhostLLM, get_llm, system_prompt
from backend.main import app


class FakeResponse:
    def __init__(self, text):
        self.text = text


class RecordingModels:
    def __init__(self):
        self.configs = []

    def generate_content(self, model, contents, config):
        self.configs.append(config)
        return FakeResponse("Hello there.")


class RecordingClient:
    def __init__(self):
        self.models = RecordingModels()


@pytest.fixture
def client():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    TestSession = sessionmaker(bind=engine, autoflush=False)

    def override_get_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    recording = RecordingClient()
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_llm] = lambda: GhostLLM(client=recording, model="test-model")

    test_client = TestClient(app)
    test_client.recording = recording
    yield test_client

    app.dependency_overrides.clear()
    engine.dispose()


# ---------------------------------------------------------------------------
# Settings API
# ---------------------------------------------------------------------------
class TestSettingsApi:

    def test_defaults_are_created_on_first_read(self, client):
        res = client.get("/settings")
        assert res.status_code == 200
        assert res.json() == {
            "display_name": "User",
            "voice_name": None,
            "speaking_rate": 1.0,
            "response_style": "balanced",
            "response_length": "medium",
        }

    def test_update_some_fields_keeps_the_rest(self, client):
        res = client.put("/settings", json={"display_name": "  Alex  ", "response_style": "playful"})
        assert res.status_code == 200
        data = res.json()
        assert data["display_name"] == "Alex"
        assert data["response_style"] == "playful"
        assert data["response_length"] == "medium"
        assert client.get("/settings").json() == data

    def test_settings_persist_across_updates(self, client):
        client.put("/settings", json={"voice_name": "Achird"})
        client.put("/settings", json={"speaking_rate": 1.25})
        data = client.get("/settings").json()
        assert data["voice_name"] == "Achird" and data["speaking_rate"] == 1.25

    def test_voice_can_be_reset_to_default(self, client):
        client.put("/settings", json={"voice_name": "Achird"})
        assert client.put("/settings", json={"voice_name": None}).json()["voice_name"] is None

    @pytest.mark.parametrize("body", [
        {"voice_name": "NotAVoice"},
        {"response_style": "grumpy"},
        {"response_length": "novel"},
        {"speaking_rate": 5},
        {"speaking_rate": 0.1},
        {"display_name": "   "},
        {"display_name": "x" * 101},
    ])
    def test_invalid_values_are_rejected(self, client, body):
        assert client.put("/settings", json=body).status_code == 422

    def test_empty_update_returns_400(self, client):
        assert client.put("/settings", json={}).status_code == 400

    def test_options_list_every_choice(self, client):
        data = client.get("/settings/options").json()
        assert [v["id"] for v in data["voices"]] == list(VOICES)
        assert [s["id"] for s in data["styles"]] == list(STYLES)
        assert [l["id"] for l in data["lengths"]] == list(LENGTHS)

    def test_settings_page_is_served(self, client):
        res = client.get("/pages/config.html")
        assert res.status_code == 200
        assert "settings.js" in res.text


# ---------------------------------------------------------------------------
# Settings change G.H.O.S.T.'s replies
# ---------------------------------------------------------------------------
class Settings:
    def __init__(self, **kw):
        self.display_name = kw.get("display_name", "User")
        self.response_style = kw.get("response_style", "balanced")
        self.response_length = kw.get("response_length", "medium")


class TestPersonality:

    def test_default_user_name_is_not_mentioned(self):
        assert "name" not in build_instructions(Settings()).lower()

    def test_display_name_is_included(self):
        assert "The user's name is Alex." in build_instructions(Settings(display_name="Alex"))

    def test_style_and_length_are_included(self):
        text = build_instructions(Settings(response_style="professional", response_length="short"))
        assert STYLES["professional"][1] in text
        assert LENGTHS["short"][1] in text

    def test_unknown_values_fall_back_to_defaults(self):
        text = build_instructions(Settings(response_style="???", response_length="???"))
        assert STYLES["balanced"][1] in text and LENGTHS["medium"][1] in text

    def test_system_prompt_adds_instructions(self):
        assert system_prompt() == SYSTEM_PROMPT
        assert system_prompt("Be brief.") == SYSTEM_PROMPT + "\n\nBe brief."


class TestSettingsAppliedToChat:

    def test_chat_sends_personality_to_gemini(self, client):
        client.put("/settings", json={"display_name": "Alex", "response_style": "playful", "response_length": "short"})
        res = client.post("/chat", json={"message": "Hi"})
        assert res.status_code == 200

        prompt = client.recording.models.configs[0]["system_instruction"]
        assert prompt.startswith(SYSTEM_PROMPT)
        assert "The user's name is Alex." in prompt
        assert STYLES["playful"][1] in prompt
        assert LENGTHS["short"][1] in prompt

    def test_changing_settings_changes_the_next_reply(self, client):
        client.post("/chat", json={"message": "Hi"})
        client.put("/settings", json={"response_style": "professional"})
        client.post("/chat", json={"message": "Hi again"})

        first, second = [c["system_instruction"] for c in client.recording.models.configs]
        assert STYLES["balanced"][1] in first
        assert STYLES["professional"][1] in second
