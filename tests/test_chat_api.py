# G.H.O.S.T. - Chat & History API Tests
# Uses an in-memory database and a fake Gemini client, so tests run offline and cost nothing.

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.db.database import Base, get_db
from backend.db import models
from backend.llm import GhostLLM, get_llm
from backend.main import app


class FakeResponse:
    def __init__(self, text):
        self.text = text


class FakeModels:
    def __init__(self):
        self.calls = []

    def generate_content(self, model, contents, config):
        self.calls.append(contents)
        return FakeResponse(f"Reply {len(self.calls)}")


class FakeClient:
    def __init__(self):
        self.models = FakeModels()


@pytest.fixture
def fake_client():
    return FakeClient()


@pytest.fixture
def client(fake_client):
    # StaticPool keeps one shared in-memory database across the test client's threads
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestSession = sessionmaker(bind=engine, autoflush=False)

    def override_get_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    llm = GhostLLM(client=fake_client, model="test-model")
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_llm] = lambda: llm

    yield TestClient(app)  # no "with" block, so the real database and reminder loop don't start

    app.dependency_overrides.clear()
    engine.dispose()


class TestChat:

    def test_new_conversation_returns_id_and_reply(self, client):
        res = client.post("/chat", json={"message": "Hello"})
        assert res.status_code == 200
        data = res.json()
        assert data["reply"] == "Reply 1"
        assert isinstance(data["conversation_id"], int)

    def test_second_message_sends_history(self, client, fake_client):
        first = client.post("/chat", json={"message": "My name is Alex"}).json()
        client.post("/chat", json={"message": "What's my name?",
                                   "conversation_id": first["conversation_id"]})

        sent = fake_client.models.calls[1]
        assert sent == [
            {"role": "user", "parts": [{"text": "My name is Alex"}]},
            {"role": "model", "parts": [{"text": "Reply 1"}]},
            {"role": "user", "parts": [{"text": "What's my name?"}]},
        ]

    def test_separate_conversations_dont_share_history(self, client, fake_client):
        client.post("/chat", json={"message": "First chat"})
        client.post("/chat", json={"message": "Second chat"})
        assert fake_client.models.calls[1] == "Second chat"

    def test_unknown_conversation_returns_404(self, client):
        res = client.post("/chat", json={"message": "Hi", "conversation_id": 999})
        assert res.status_code == 404

    def test_empty_message_returns_400(self, client):
        res = client.post("/chat", json={"message": "   "})
        assert res.status_code == 400


class TestHistory:

    def test_get_conversation_returns_messages_in_order(self, client):
        cid = client.post("/chat", json={"message": "Hello"}).json()["conversation_id"]
        client.post("/chat", json={"message": "Again", "conversation_id": cid})

        res = client.get(f"/conversations/{cid}")
        assert res.status_code == 200
        roles_and_text = [(m["role"], m["content"]) for m in res.json()["messages"]]
        assert roles_and_text == [
            ("user", "Hello"), ("assistant", "Reply 1"),
            ("user", "Again"), ("assistant", "Reply 2"),
        ]

    def test_get_missing_conversation_returns_404(self, client):
        assert client.get("/conversations/999").status_code == 404

    def test_delete_conversation(self, client):
        cid = client.post("/chat", json={"message": "Hello"}).json()["conversation_id"]
        assert client.delete(f"/conversations/{cid}").status_code == 200
        assert client.get(f"/conversations/{cid}").status_code == 404

    def test_delete_missing_conversation_returns_404(self, client):
        assert client.delete("/conversations/999").status_code == 404


class FailingModels:
    def generate_content(self, model, contents, config):
        err = Exception("503 UNAVAILABLE")
        err.code = 503
        raise err


class TestFailedCalls:

    def test_busy_gemini_returns_503_and_saves_nothing(self, client):
        busy_llm = GhostLLM(client=type("C", (), {"models": FailingModels()})(),
                            model="test-model", sleep=lambda s: None)
        app.dependency_overrides[get_llm] = lambda: busy_llm

        res = client.post("/chat", json={"message": "Hello"})
        assert res.status_code == 503
        assert client.get("/conversations/1").status_code == 404

    def test_failed_call_keeps_existing_conversation_unchanged(self, client):
        cid = client.post("/chat", json={"message": "Hello"}).json()["conversation_id"]

        busy_llm = GhostLLM(client=type("C", (), {"models": FailingModels()})(),
                            model="test-model", sleep=lambda s: None)
        app.dependency_overrides[get_llm] = lambda: busy_llm

        res = client.post("/chat", json={"message": "Still there?", "conversation_id": cid})
        assert res.status_code == 503
        assert len(client.get(f"/conversations/{cid}").json()["messages"]) == 2


class TestFrontend:

    def test_home_page_serves_chat_ui(self, client):
        res = client.get("/")
        assert res.status_code == 200
        assert "G.H.O.S.T." in res.text

    def test_api_routes_still_work_with_frontend_mounted(self, client):
        assert client.get("/health").json() == {"status": "Ghost online"}
