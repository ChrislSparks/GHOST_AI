# Tests alerts for tasks.
# Uses pytest.

import pytest

from backend.commands.tasks import describe_task_outcome
from backend.task_runner import execute_task

class TestTaskAlertsAndMessages:
    # Tests that get_task_alerts returns finished tasks that have not been acknowledged
    def test_get_task_alerts_returns_finished_unacknowledged_tasks(self, service):
        done = service.create_task("Done", "get_time")
        service.complete_task(done.id, "ok")
        failed = service.create_task("Failed", "get_time")
        service.fail_task(failed.id, "boom")
        service.create_task("Waiting", "get_time")
        running = service.create_task("Running", "get_time")
        service.start_task(running.id)

        alerts = service.get_task_alerts()

        assert [t.title for t in alerts] == ["Done", "Failed"]

    # Tests that acknowledging a task removes it from the alerts list
    def test_acknowledged_tasks_leave_the_alert_list(self, service):
        task = service.create_task("Done", "get_time")
        service.complete_task(task.id, "ok")

        service.acknowledge_task(task.id)

        assert service.get_task_alerts() == []

    # Tests that acknowledging a task rejects an unknown ID
    def test_acknowledge_task_rejects_unknown_id(self, service):
        with pytest.raises(ValueError):
            service.acknowledge_task(9999)

    # Tests that updating a message changes its text
    def test_update_message_changes_the_text(self, service):
        conversation = service.create_conversation()
        message = service.add_message(conversation.id, "assistant", "old")

        updated = service.update_message(message.id, "new")

        assert updated.content == "new"

    # Tests that updating a message returns None for an unknown ID
    def test_update_message_returns_none_for_unknown_id(self, service):
        assert service.update_message(9999, "anything") is None

    # Tests that linking a task to a message stores the message ID
    def test_link_task_message_stores_the_message_id(self, service):
        conversation = service.create_conversation()
        message = service.add_message(conversation.id, "assistant", "Got it!")
        task = service.create_task("Check Time", "get_time")

        linked = service.link_task_message(task.id, message.id)

        assert linked.message_id == message.id

    # Tests that linking a task to a message rejects an unknown task
    def test_link_task_message_rejects_unknown_task(self, service):
        with pytest.raises(ValueError):
            service.link_task_message(9999, 1)


class TestDescribeTaskOutcome:
    # Tests that a pending task returns a message saying it has started
    def test_pending_task_says_started(self, service):
        task = service.create_task("Check Time", "get_time")

        assert describe_task_outcome(task) == "Got it! Task started: Check Time."

    # Tests that a completed task returns a message with the result
    def test_completed_task_includes_the_result(self, service):
        task = service.create_task("Check Time", "get_time")
        service.complete_task(task.id, "It's 3:42 PM.")

        assert describe_task_outcome(task) == "Task completed: Check Time. It's 3:42 PM."

    # Tests that a failed task returns a message with the failure reason
    def test_failed_task_includes_the_reason(self, service):
        task = service.create_task("Fly", "fly_to_moon")
        service.fail_task(task.id, "Unknown action.")

        assert describe_task_outcome(task) == "Task failed: Fly. Unknown action."


class TestExecuteTaskUpdatesMessage:
    # Tests that completing a task rewrites the announcing message
    def test_completed_task_rewrites_the_announcing_message(self, db, service):
        conversation = service.create_conversation()
        message = service.add_message(conversation.id, "assistant", "Got it! Task started: Check Time.")
        task = service.create_task("Check Time", "get_time")
        service.link_task_message(task.id, message.id)

        execute_task(db, task.id)

        saved = service.get_messages(conversation.id)[0]
        assert saved.content.startswith("Task completed: Check Time. It's")

    # Tests that failing a task rewrites the announcing message with the failure reason
    def test_failed_task_rewrites_the_message_with_the_reason(self, db, service):
        conversation = service.create_conversation()
        message = service.add_message(conversation.id, "assistant", "Got it! Task started: Fly.")
        task = service.create_task("Fly", "fly_to_moon")
        service.link_task_message(task.id, message.id)

        execute_task(db, task.id)

        saved = service.get_messages(conversation.id)[0]
        assert saved.content.startswith("Task failed: Fly.")
        assert "Unknown action" in saved.content