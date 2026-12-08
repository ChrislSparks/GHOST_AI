# Runs tasks: finds a task's action, runs it, and records the result or the failure reason.

import json
import logging

from backend.actions import ACTIONS
from backend.db.crud import DatabaseService
from backend.db.database import SessionLocal
from backend.commands.tasks import describe_task_outcome

logger = logging.getLogger(__name__)

# Executes a task by its ID, running the associated action and handling success or failure.
def _run_task(db, task_id: int):
    service = DatabaseService(db)
    task = service.start_task(task_id)  # raises if the task doesn't exist or isn't pending
    action_name = task.action
    raw_parameters = task.parameters

    # Read the parameters
    try:
        params = json.loads(raw_parameters or "{}")
        if not isinstance(params, dict):
            raise ValueError
    except ValueError:
        return service.fail_task(task_id, "The task's parameters are not valid.")

    # Find the action
    action = ACTIONS.get(action_name)
    if action is None:
        supported = ", ".join(sorted(ACTIONS))
        return service.fail_task(task_id, f"Unknown action '{action_name}'. Supported actions: {supported}.")

    # Run it
    try:
        result = action(params, service)
    except ValueError as error:
        # A readable problem the action reported (missing parameter, unknown place, etc.)
        db.rollback()  # discard any half-finished database work
        return service.fail_task(task_id, str(error))
    except Exception:
        # Anything unexpected: log the details, but show the user a plain message
        logger.exception("Task %s (%s) crashed", task_id, action_name)
        db.rollback()
        return service.fail_task(task_id, "Something went wrong while running this task.")

    return service.complete_task(task_id, str(result))

# Runs one pending task, then updates the chat message that announced it
def execute_task(db, task_id: int):
    task = _run_task(db, task_id)

    if task.message_id is not None:
        DatabaseService(db).update_message(task.message_id, describe_task_outcome(task))

    return task

# Runs a task in the background, handling database session management and logging any exceptions.
def run_task_in_background(task_id: int) -> None:
    db = SessionLocal()
    try: 
        execute_task(db, task_id)
    except Exception:
        logger.exception("Could not run task %s", task_id)
    finally:
        db.close()

# Recovers tasks that were in progress when the server restarted, marking them as failed due to interruption.
def recover_interrupted_tasks(db) -> int:
    service = DatabaseService(db)
    stuck_ids = [task.id for task in service.list_tasks(status="in_progress")]
    for task_id in stuck_ids:
        service.fail_task(task_id, "Interrupted because the server restarted.")
    return len(stuck_ids)