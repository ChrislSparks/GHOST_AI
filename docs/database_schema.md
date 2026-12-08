# Database Schema

Database: SQLite (file: `ghost.db`), managed with SQLAlchemy.
Models are defined in `backend/db/models.py`.
All `created_at` values are filled in automatically by the models and are stored in UTC.

## conversations
| Column     | Type     | Notes                      |
|------------|----------|----------------------------|
| id         | integer  | Primary key                |
| title      | string   | Default "New conversation" |
| created_at | datetime |                            |

## messages
| Column          | Type     | Notes                                   |
|-----------------|----------|-----------------------------------------|
| id              | integer  | Primary key                             |
| conversation_id | integer  | Foreign key to conversations.id         |
| role            | string   | "user" or "assistant"                   |
| content         | text     | The message text                        |
| input_type      | string   | "voice" or "text"                       |
| created_at      | datetime |                                         |

## reminders
| Column          | Type     | Notes                                      |
|-----------------|----------|--------------------------------------------|
| id              | integer  | Primary key                                |
| message         | string   | Reminder text                              |
| remind_at       | datetime | When it triggers next (UTC)                |
| recurrence      | string   | once (default), daily, weekly, or monthly  |
| is_triggered    | boolean  | True once a one-time reminder has fired    |
| is_acknowledged | boolean  | True once the user dismisses the alert     |
| alert_ready     | boolean  | True while an alert is waiting to be shown |
| created_at      | datetime | Set when created (UTC)                     |

**How alerts work:**
- The scheduler checks every 5 seconds for reminders that are due.
- A one-time reminder is marked `is_triggered` and won't fire again. A recurring one stays active and moves `remind_at` to its next occurrence.
- Either way, `alert_ready` becomes true until the user dismisses the alert, which sets `is_acknowledged`.

## tasks
| Column          | Type     | Notes                                                                          |
|-----------------|----------|--------------------------------------------------------------------------------|
| id              | integer  | Primary key                                                                    |
| title           | string   | Readable description, e.g. "Turn off the living room lights"                   |
| action          | string   | Which supported action to run, e.g. get_time or set_light                      |
| parameters      | text     | The action's inputs as JSON, e.g. {"room": "living room"}                      |
| status          | string   | pending (default), in_progress, completed, or failed                           |
| result          | text     | Optional; what the action returned when it succeeded                           |
| failure_reason  | string   | Optional; why the action failed                                                |
| created_at      | datetime | Set when the task is created (UTC)                                             |
| completed_at    | datetime | Optional; set when the task finishes (UTC)                                     |
| message_id      | integer  | Optional; the chat message that announced the task, rewritten when it finishes |
| is_acknowledged | boolean  | Default false; true once the user dismisses the "task finished" alert          |

**How tasks work:**
- A task is a request for the assistant to do something, such as turn off a light or get the weather.
- It starts as `pending`, becomes `in_progress` while the action runs, then ends as `completed` (with a `result`) or `failed` (with a `failure_reason`).

## user_settings
| Column          | Type    | Notes                     |
|-----------------|---------|---------------------------|
| id              | integer | Primary key               |
| display_name    | string  | Default "User"            |
| wake_phrase     | string  | Default "Hey Ghost"       |
| voice_name      | string  | Optional                  |
| speaking_rate   | float   | Default 1.0               |
| response_style  | string  | Default "balanced"        |
| response_length | string  | Default "medium"          |
| save_history    | boolean | Default true              |

## Relationships
- One conversation has many messages. Deleting a conversation deletes its messages.

## Time zones
All datetimes (`created_at`, `remind_at`) are stored in **UTC** as naive datetimes,
because SQLite does not keep time zone information. The frontend converts the user's
local time to UTC before sending it to the API, and converts back for display.
The scheduler compares `remind_at` against the current UTC time.