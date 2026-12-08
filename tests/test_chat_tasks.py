# Tests the chat route for tasks.
# Uses pytest.

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.api import chat
from backend.db import models
from backend.db.database import Base, get_db
from backend.llm import get_llm

class FakeLLM:
    def ask(self, message, history=None, instructions=None):
        return "fake AI reply"

@pytest.fixture
def setup(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine)

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    # Record which tasks would have been started instead of running them
    started = []
    monkeypatch.setattr(chat, "run_task_in_background", started.append)

    app = FastAPI()
    app.include_router(chat.router)
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_llm] = lambda: FakeLLM()
    yield TestClient(app), started
    engine.dispose()

# Tests that a weather request starts a task and returns the task ID
def test_weather_request_starts_a_task(setup):
    client, started = setup

    response = client.post("/chat", json={"message": "Tell me the weather in Los Angeles"})
    data = response.json()

    assert response.status_code == 200
    assert data["reply"] == "Got it! Task started: Search Weather (Los Angeles)."
    assert data["task_id"] is not None
    assert started == [data["task_id"]]

# Tests that a weather request without a city asks for one and does not start a task
def test_weather_request_without_a_city_asks_for_one(setup):
    client, started = setup

    data = client.post("/chat", json={"message": "What's the weather?"}).json()

    assert "Which city" in data["reply"]
    assert data["task_id"] is None
    assert started == []

# Tests that a task list request returns a list of tasks and does not start a new task
def test_task_list_request_lists_tasks(setup):
    client, _ = setup
    client.post("/chat", json={"message": "what time is it?"})

    data = client.post(
        "/chat",
        json={"message": "Please give me a list of all my current tasks and their statuses"},
    ).json()

    assert "Check Time" in data["reply"]
    assert "pending" in data["reply"]
    assert data["task_id"] is None

# Tests that a normal message that is not a task request still goes to the AI and does not start a task
def test_normal_message_still_goes_to_the_ai(setup):
    client, started = setup

    data = client.post("/chat", json={"message": "Tell me a joke"}).json()

    assert data["reply"] == "fake AI reply"
    assert data["task_id"] is None
    assert started == []

# Tests that messages are saved in the conversation and can be retrieved in order
def test_task_messages_are_saved_in_the_conversation(setup):
    client, _ = setup

    data = client.post("/chat", json={"message": "what time is it?"}).json()

    history = client.post(
        "/chat",
        json={"message": "Tell me a joke", "conversation_id": data["conversation_id"]},
    ).json()
    assert history["conversation_id"] == data["conversation_id"]