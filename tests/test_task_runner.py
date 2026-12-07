# Tests for the task runner functions in backend/task_runner.py.
# Uses pytest.

import pytest

from backend.actions import ACTIONS
from backend.task_runner import execute_task, recover_interrupted_tasks

class TestExecuteTask:
    # Tests that a task runs its action and stores the result in the database
    def test_runs_action_and_stores_result(self, db, service, monkeypatch):
        monkeypatch.setitem(ACTIONS, "greet", lambda params, svc: f"hello {params['name']}")
        task = service.create_task("Greet", "greet", {"name": "Ada"})

        done = execute_task(db, task.id)

        assert done.status == "completed"
        assert done.result == "hello Ada"
        assert done.completed_at is not None

    # Tests that a task with an unknown action fails and records the reason
    def test_unknown_action_fails_with_reason(self, db, service):
        task = service.create_task("Fly", "fly_to_moon")

        failed = execute_task(db, task.id)

        assert failed.status == "failed"
        assert "Unknown action" in failed.failure_reason

    # Tests that a ValueError from an action becomes a failure reason
    def test_value_error_becomes_failure_reason(self, db, service, monkeypatch):
        def broken(params, svc):
            raise ValueError("Missing required parameter: room")

        monkeypatch.setitem(ACTIONS, "broken", broken)
        task = service.create_task("Broken", "broken")

        failed = execute_task(db, task.id)

        assert failed.status == "failed"
        assert failed.failure_reason == "Missing required parameter: room"

    # Tests that an unexpected error does not crash or leak details
    def test_unexpected_error_does_not_crash_or_leak_details(self, db, service, monkeypatch):
        def crashing(params, svc):
            raise RuntimeError("secret internal detail")

        monkeypatch.setitem(ACTIONS, "crashing", crashing)
        task = service.create_task("Crash", "crashing")

        failed = execute_task(db, task.id)

        assert failed.status == "failed"
        assert failed.failure_reason == "Something went wrong while running this task."

    # Tests that invalid JSON parameters cause a task to fail with a clear message
    def test_invalid_parameters_fail(self, db, service):
        task = service.create_task("Bad", "get_time")
        task.parameters = "{not json"
        db.commit()

        failed = execute_task(db, task.id)

        assert failed.status == "failed"
        assert "parameters" in failed.failure_reason

    # Tests that a task cannot be executed more than once
    def test_does_not_run_a_task_twice(self, db, service):
        task = service.create_task("Time", "get_time")
        execute_task(db, task.id)

        with pytest.raises(ValueError):
            execute_task(db, task.id)

    # Tests that a real action completes successfully
    def test_real_action_get_time_completes(self, db, service):
        task = service.create_task("Time", "get_time")

        done = execute_task(db, task.id)

        assert done.status == "completed"
        assert done.result.startswith("It's")

    # Tests that a real action reports a missing required parameter
    def test_real_action_reports_bad_parameter(self, db, service):
        task = service.create_task("Time", "get_time", {"timezone": "Not/AZone"})

        failed = execute_task(db, task.id)

        assert failed.status == "failed"
        assert "Unknown time zone" in failed.failure_reason


class TestRecoverInterruptedTasks:
    # Tests that tasks that were in progress when the server restarted are marked as failed
    def test_marks_in_progress_tasks_failed(self, db, service):
        stuck = service.create_task("Stuck", "get_time")
        service.start_task(stuck.id)
        waiting = service.create_task("Waiting", "get_time")

        count = recover_interrupted_tasks(db)

        assert count == 1
        assert service.get_task(stuck.id).status == "failed"
        assert service.get_task(waiting.id).status == "pending"