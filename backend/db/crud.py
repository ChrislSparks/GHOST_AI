# Create, Read, Update, Delete (CRUD) functions for the database

import json
from datetime import datetime, timezone
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session
from backend.db.models import Conversation, Message, Reminder, Task, UserSettings
VALID_RECURRENCES = {"once", "daily", "weekly", "monthly"}
VALID_TASK_STATUSES = {"pending", "in_progress", "completed", "failed"}

# Retrieve the current UTC time without timezone information
def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)

class DatabaseService:
    
    def __init__(self, db: Session):
        self.db = db

    # Creates a conversation and adds it to the database
    def create_conversation(self, title: str = "New conversation") -> Conversation:
        conversation = Conversation(title=title)
        self.db.add(conversation)
        self.db.commit()
        self.db.refresh(conversation)
        return conversation
    
    # Returns a conversation by id, or None if it doesn't exist
    def get_conversation(self, conversation_id: int) -> Conversation | None:
        return self.db.get(Conversation, conversation_id)

    # Returns a conversation's messages, oldest first (only the last `limit` if given)
    def get_messages(self, conversation_id: int, limit: int | None = None) -> list[Message]:
        stmt = (
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.id.desc())
        )
        if limit is not None:
            stmt = stmt.limit(limit)
        return list(reversed(self.db.scalars(stmt).all()))

    # Lists conversations with a summary of each, most recently active first.
    # search (optional) matches the title or any message text, case-insensitive.
    def list_conversations(self, search: str | None = None) -> list[dict]:
        stats = (
            select(
                Message.conversation_id.label("cid"),
                func.count(Message.id).label("message_count"),
                func.sum(case((Message.input_type == "voice", 1), else_=0)).label("voice_count"),
                func.max(Message.created_at).label("last_at"),
                func.max(Message.id).label("last_id"),
            )
            .group_by(Message.conversation_id)
            .subquery()
        )

        stmt = (
            select(Conversation, stats.c.message_count, stats.c.voice_count, stats.c.last_at, Message.content)
            .outerjoin(stats, stats.c.cid == Conversation.id)
            .outerjoin(Message, Message.id == stats.c.last_id)
        )

        if search and search.strip():
            pattern = f"%{search.strip()}%"
            matching = select(Message.conversation_id).where(Message.content.ilike(pattern))
            stmt = stmt.where(or_(Conversation.title.ilike(pattern), Conversation.id.in_(matching)))

        rows = self.db.execute(stmt).all()
        results = [
            {
                "conversation": convo,
                "message_count": count or 0,
                "voice_count": int(voice or 0),
                "last_activity": last_at or convo.created_at,
                "preview": (preview or "")[:160],
            }
            for convo, count, voice, last_at, preview in rows
        ]
        results.sort(key=lambda r: (r["last_activity"], r["conversation"].id), reverse=True)
        return results

    # Renames a conversation; returns None if it doesn't exist
    def rename_conversation(self, conversation_id: int, title: str) -> Conversation | None:
        title = title.strip()
        if not title:
            raise ValueError("Title cannot be empty")
        conversation = self.get_conversation(conversation_id)
        if conversation is None:
            return None
        conversation.title = title[:200]
        self.db.commit()
        self.db.refresh(conversation)
        return conversation

    # Returns the user's settings, creating the default row the first time
    def get_settings(self) -> UserSettings:
        settings = self.db.scalars(select(UserSettings).order_by(UserSettings.id)).first()
        if settings is None:
            settings = UserSettings()
            self.db.add(settings)
            self.db.commit()
            self.db.refresh(settings)
        return settings

    # Updates only the given settings fields (validation happens in the API layer)
    def update_settings(self, **changes) -> UserSettings:
        settings = self.get_settings()
        for field, value in changes.items():
            if not hasattr(settings, field):
                raise ValueError(f"Unknown setting: {field}")
            setattr(settings, field, value)
        self.db.commit()
        self.db.refresh(settings)
        return settings

    # Deletes a conversation and all of its messages; returns False if it didn't exist
    def delete_conversation(self, conversation_id: int) -> bool:
        conversation = self.get_conversation(conversation_id)
        if conversation is None:
            return False
        self.db.delete(conversation)
        self.db.commit()
        return True

    # Creates a message and adds it to the database
    def add_message(
        self,
        conversation_id: int,
        role: str,
        content: str,
        input_type: str = "text",
    ) -> Message:
        if role not in ("user", "assistant"):
            raise ValueError("role must be 'user' or 'assistant'")
        message = Message(
            conversation_id=conversation_id,
            role=role,
            content=content,
            input_type=input_type,
        )
        self.db.add(message)
        self.db.commit()
        self.db.refresh(message)
        return message

    # Creates a reminder and adds it to the database
    def create_reminder(self, message: str, remind_at: datetime, recurrence: str = "once") -> Reminder:
        message = message.strip()
        if not message:
            raise ValueError("Reminder message cannot be empty.")

        recurrence = recurrence.lower().strip()
        if recurrence not in VALID_RECURRENCES:
            raise ValueError("Recurrence must be once, daily, weekly, or monthly.")

        if remind_at.tzinfo is not None:
            remind_at = remind_at.astimezone(timezone.utc).replace(tzinfo=None)

        if remind_at <= _utc_now():
            raise ValueError("Reminder time must be in the future.")

        reminder = Reminder(message=message, remind_at=remind_at, recurrence=recurrence)
        self.db.add(reminder)
        self.db.commit()
        self.db.refresh(reminder)
        return reminder

    # Retrieves all active (not triggered) reminders from the database
    def get_active_reminders(self) -> list[Reminder]:
        stmt = (
            select(Reminder)
            .where(Reminder.is_triggered == False)
            .order_by(Reminder.remind_at)
        )
        return list(self.db.scalars(stmt))

    # Retrieves all reminders that are due (remind_at <= now) and not triggered
    def get_due_reminders(self, now: datetime | None = None) -> list[Reminder]:
        now = now or _utc_now()
        stmt = (
            select(Reminder)
            .where(Reminder.is_triggered == False)
            .where(Reminder.remind_at <= now)
            .order_by(Reminder.remind_at)
        )
        return list(self.db.scalars(stmt))

    # Marks a reminder as triggered in the database
    def mark_triggered(self, reminder_id: int) -> Reminder:
        reminder = self.db.get(Reminder, reminder_id)
        if reminder is None:
            raise ValueError(f"Reminder with id {reminder_id} does not exist.")
        reminder.is_triggered = True
        reminder.alert_ready = True  # Set alert_ready to True when triggered
        reminder.is_acknowledged = False  # Reset is_acknowledged to False when triggered
        self.db.commit()
        self.db.refresh(reminder)
        return reminder

    # Retrieves all pending (not triggered and not acknowledged) reminders from the database
    def get_pending_alerts(self, now: datetime | None = None) -> list[Reminder]:
        now = now or _utc_now()
        stmt = (
            select(Reminder)
            .where(Reminder.alert_ready.is_(True))
            .where(Reminder.is_acknowledged.is_(False))
            .order_by(Reminder.remind_at)
        )
        return list(self.db.scalars(stmt))

    # Acknowledges a reminder in the database
    def acknowledge_reminder(self, reminder_id: int) -> Reminder:
        reminder = self.db.get(Reminder, reminder_id)
        if reminder is None:
            raise ValueError(f"Reminder with id {reminder_id} does not exist.")
        reminder.is_acknowledged = True
        reminder.alert_ready = False  # Set alert_ready to False when acknowledged
        self.db.commit()
        self.db.refresh(reminder)
        return reminder

    # Creates a task and adds it to the database
    def create_task(self, title: str, action: str, parameters: dict | None = None) -> Task:
        title = title.strip()
        if not title:
            raise ValueError("Task title cannot be empty.")
        action = action.strip()
        if not action:
            raise ValueError("Task action cannot be empty.")
        parameters = parameters or {}
        if not isinstance(parameters, dict):
            raise ValueError("Task parameters must be a dictionary.")
        try: 
            parameters_json = json.dumps(parameters)
        except TypeError:
            raise ValueError("Task parameters must be JSON serializable.") from None
        
        task = Task(title=title[:300], action=action[:50], parameters=parameters_json)
        self.db.add(task)
        self.db.commit()
        self.db.refresh(task)
        return task

    # Retrieves a task by id, or None if it doesn't exist
    def get_task(self, task_id: int) -> Task | None:
        return self.db.get(Task, task_id)

    # Starts a task by changing its status to "in_progress"
    def start_task(self, task_id: int) -> Task:
        task = self.db.get(Task, task_id)
        if task is None:
            raise ValueError(f"Task with id {task_id} does not exist.")
        if task.status != "pending":
            raise ValueError(f"Task with id {task_id} is already {task.status}.")
        task.status = "in_progress"
        self.db.commit()
        self.db.refresh(task)
        return task

    # Completes a task by changing its status to "completed"
    def complete_task(self, task_id: int, result: str | None = None) -> Task:
        task = self.db.get(Task, task_id)
        if task is None:
            raise ValueError(f"Task with id {task_id} does not exist.")
        if task.status != "completed":
            task.status = "completed"
            task.result = result
            task.failure_reason = None
            task.completed_at = _utc_now()
        self.db.commit()
        self.db.refresh(task)
        return task

    # Fails a task by changing its status to "failed" and recording the reason
    def fail_task(self, task_id: int, reason: str) -> Task:
        task = self.db.get(Task, task_id)
        if task is None:
            raise ValueError(f"Task with id {task_id} does not exist.")
        task.status = "failed"
        task.failure_reason = (reason.strip() or "Unknown error.")[:500]
        task.result = None
        task.completed_at = _utc_now()
        self.db.commit()
        self.db.refresh(task)
        return task

    # Lists tasks, optionally filtered by status (pending, in_progress, completed, failed)
    def list_tasks(self, status: str | None = None) -> list[Task]:
        stmt = select(Task).order_by(Task.id.desc())
        if status is not None:
            if status not in VALID_TASK_STATUSES:
                raise ValueError("Status must be pending, in_progress, completed, or failed.")
            stmt = stmt.where(Task.status == status)
        return list(self.db.scalars(stmt))

        # Remembers which chat message announced a task, so it can be updated when the task finishes
    def link_task_message(self, task_id: int, message_id: int) -> Task:
        task = self.db.get(Task, task_id)
        if task is None:
            raise ValueError(f"Task with id {task_id} does not exist.")
        task.message_id = message_id
        self.db.commit()
        self.db.refresh(task)
        return task

    # Replaces the text of a saved message; returns None if it no longer exists
    def update_message(self, message_id: int, content: str) -> Message | None:
        message = self.db.get(Message, message_id)
        if message is None:
            return None
        message.content = content
        self.db.commit()
        self.db.refresh(message)
        return message

    # Finished tasks (completed or failed) the user hasn't dismissed yet, oldest first
    def get_task_alerts(self) -> list[Task]:
        stmt = (
            select(Task)
            .where(Task.status.in_(("completed", "failed")))
            .where(Task.is_acknowledged.is_(False))
            .order_by(Task.id)
        )
        return list(self.db.scalars(stmt))

    # Marks a task's alert as dismissed
    def acknowledge_task(self, task_id: int) -> Task:
        task = self.db.get(Task, task_id)
        if task is None:
            raise ValueError(f"Task with id {task_id} does not exist.")
        task.is_acknowledged = True
        self.db.commit()
        self.db.refresh(task)
        return task