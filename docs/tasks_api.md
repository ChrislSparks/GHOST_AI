# Tasks API

A task is an action the assistant runs for the user. Tasks run in the background,
so a request returns right away and the status changes as the task progresses:
pending -> in_progress -> completed or failed.

## Starting a task from chat
The chat starts tasks from plain requests. `POST /chat` returns `task_id` when a task was started.

- "Tell me the weather in Los Angeles" (add "in celsius" for Celsius)
- "What time is it?"
- "Summarize this conversation" / "Export conversation 3"
- "Give me a list of all my current tasks and their statuses"

## Endpoints
| Method | Path                    | What it does                                                   |
|--------|-------------------------|----------------------------------------------------------------|
| POST   | /tasks                  | Create a task and start it. Returns 202 with status "pending". |
| GET    | /tasks                  | List tasks, newest first. Optional `?status=`.                 |
| GET    | /tasks/actions          | List the supported action names.                               |
| GET    | /tasks/alerts           | Finished tasks the user hasn't dismissed.                      |
| GET    | /tasks/{id}             | One task, for checking its status.                             |
| POST   | /tasks/{id}/acknowledge | Dismiss a task's alert.                                        |

## Create a task
Request:
{ "title": "Get the weather", "action": "get_weather", "parameters": { "location": "Los Angeles" } }

Response (202):
{
  "id": 1,
  "title": "Get the weather",
  "action": "get_weather",
  "parameters": { "location": "Los Angeles" },
  "status": "pending",
  "result": null,
  "failure_reason": null,
  "is_acknowledged": false,
  "created_at": "2026-12-08T17:21:06",
  "completed_at": null,
  "message": "Got it! Task started: Get the weather."
}

`message` is the ready-made chat wording for the task's current state. Times are UTC.

## Actions
| Action                    | Parameters                                           | Slow?                          |
|---------------------------|------------------------------------------------------|--------------------------------|
| get_time                  | optional `timezone`                                  | No                             |
| get_weather               | `location`, optional `units` (fahrenheit or celsius) | Yes (internet)                 |
| summarize_conversation    | `conversation_id`                                    | Yes (AI call)                  |
| draft_text                | `request`, optional `tone`                           | Yes (AI call)                  |
| export_conversation       | `conversation_id`                                    | No (writes a file to exports/) |
| cleanup_old_conversations | `days`, `confirm` (must be true)                     | No                             |

An unknown action or a missing parameter doesn't return an error. The task ends as
"failed" with the reason in `failure_reason`.

## How the frontend uses it
- After a chat reply with `task_id`, check `GET /tasks/{id}` every 1.5 seconds until the
  status is completed or failed, then replace the chat message with `message`.
- `task-alerts.js` checks `GET /tasks/alerts` every 3 seconds, shows a popup for each
  finished task, and calls `POST /tasks/{id}/acknowledge` when the user dismisses it.
- Tasks left in progress when the server restarts are marked failed at startup.