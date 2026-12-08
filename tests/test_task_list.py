# Tests the task formatter.
# Uses pytest.

from backend.commands.tasks import describe_tasks

# Tests that an empty task list returns a message saying there are no tasks
def test_empty_list_says_there_are_no_tasks():
    assert "don't have any tasks" in describe_tasks([])

# Tests that a list of tasks is formatted correctly with their statuses and results
def test_list_shows_status_result_and_failure_reason(service):
    done = service.create_task("Check Time", "get_time")
    service.complete_task(done.id, result="It's 3:42 PM.")
    failed = service.create_task("Search Weather (Atlantis)", "get_weather")
    service.fail_task(failed.id, "Could not find a place called 'Atlantis'.")
    service.create_task("Summarize Conversation", "summarize_conversation")

    reply = describe_tasks(service.list_tasks())

    assert "Here are your tasks:" in reply
    assert "3. Check Time: completed. It's 3:42 PM." in reply
    assert "2. Search Weather (Atlantis): failed. Could not find a place called 'Atlantis'." in reply
    assert "1. Summarize Conversation: pending" in reply

# Tests that the in-progress status is readable
def test_in_progress_status_is_readable(service):
    task = service.create_task("Check Time", "get_time")
    service.start_task(task.id)

    assert "in progress" in describe_tasks(service.list_tasks())

# Tests that a long list of tasks is shortened to show only the most recent ones
def test_long_lists_show_only_the_most_recent(service):
    for number in range(12):
        service.create_task(f"Task {number}", "get_time")

    reply = describe_tasks(service.list_tasks())

    assert "10 most recent" in reply
    assert len(reply.splitlines()) == 11   # heading + 10 tasks