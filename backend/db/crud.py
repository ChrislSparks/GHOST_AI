# Create, Read, Update, Delete (CRUD) functions for the database

from datetime import datetime, timezone
from sqlalchemy import select
from sqlalchemy.orm import Session
from backend.db.models import Conversation, Message, Reminder
VALID_RECURRENCES = {"once", "daily", "weekly", "monthly"}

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