# Unit tests for tasks API endpoints.
# Uses pytest.

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.api import tasks
from backend.db import models
from backend.db.database import Base, get_db
from backend.task_runner import execute_task

@pytest.fixture
def client(monkeypatch):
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

    # Run background tasks against the test database instead of the real one
    def run_in_test_db(task_id):
        session = TestingSession()
        try:
            execute_task(session, task_id)
        finally:
            session.close()

    monkeypatch.setattr(tasks, "run_task_in_background", run_in_test_db)

    app = FastAPI()
    app.include_router(tasks.router)
    app.dependency_overrides[get_db] = override_get_db
    yield TestClient(app)
    engine.dispose()

# Tests that creating a task returns a pending task, which eventually completes
def test_create_task_returns_pending_then_completes(client):
    response = client.post("/tasks", json={"title": "Get the time", "action": "get_time"})

    assert response.status_code == 202
    assert response.json()["status"] == "pending"

    task = client.get(f"/tasks/{response.json()['id']}").json()
    assert task["status"] == "completed"
    assert task["result"].startswith("It's")

# Tests that creating a task with an unknown action returns a failed task with a clear reason
def test_unknown_action_ends_up_failed_with_reason(client):
    task_id = client.post("/tasks", json={"title": "Fly", "action": "fly_to_moon"}).json()["id"]

    task = client.get(f"/tasks/{task_id}").json()

    assert task["status"] == "failed"
    assert "Unknown action" in task["failure_reason"]

# Tests that parameters are returned as an object
def test_parameters_are_returned_as_an_object(client):
    response = client.post(
        "/tasks",
        json={"title": "Time", "action": "get_time", "parameters": {"timezone": "America/Los_Angeles"}},
    )

    assert response.json()["parameters"] == {"timezone": "America/Los_Angeles"}

# Tests that creating a task with an empty title returns a 400 error
def test_create_task_rejects_empty_title(client):
    response = client.post("/tasks", json={"title": "  ", "action": "get_time"})

    assert response.status_code == 400

# Tests that getting a task with an unknown action returns a 400 error
def test_get_unknown_task_returns_404(client):
    assert client.get("/tasks/9999").status_code == 404

# Tests that listing tasks can filter by status
def test_list_tasks_can_filter_by_status(client):
    client.post("/tasks", json={"title": "Time", "action": "get_time"})
    client.post("/tasks", json={"title": "Fly", "action": "fly_to_moon"})

    everything = client.get("/tasks").json()
    only_failed = client.get("/tasks", params={"status": "failed"}).json()

    assert len(everything) == 2
    assert [t["title"] for t in only_failed] == ["Fly"]

# Tests that listing tasks with an invalid status returns a 400 error
def test_list_tasks_rejects_invalid_status(client):
    assert client.get("/tasks", params={"status": "sleeping"}).status_code == 400

# Tests that the actions endpoint lists supported actions
def test_actions_endpoint_lists_supported_actions(client):
    names = client.get("/tasks/actions").json()

    assert "get_time" in names
    assert "get_weather" in names

# Tests that the task response includes a ready-made message describing its state
def test_task_response_includes_ready_made_message(client):
    task_id = client.post("/tasks", json={"title": "Get the time", "action": "get_time"}).json()["id"]

    task = client.get(f"/tasks/{task_id}").json()

    assert task["message"].startswith("Task completed: Get the time. It's")

# Tests that the alerts endpoint lists finished tasks until they are acknowledged
def test_alerts_list_finished_tasks_until_acknowledged(client):
    task_id = client.post("/tasks", json={"title": "Get the time", "action": "get_time"}).json()["id"]

    assert [t["id"] for t in client.get("/tasks/alerts").json()] == [task_id]

    response = client.post(f"/tasks/{task_id}/acknowledge")

    assert response.status_code == 200
    assert response.json()["is_acknowledged"] is True
    assert client.get("/tasks/alerts").json() == []

# Tests that acknowledging an unknown task returns a 404 error
def test_acknowledge_unknown_task_returns_404(client):
    assert client.post("/tasks/9999/acknowledge").status_code == 404