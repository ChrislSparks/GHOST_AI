# Scheduler File for Reminder Functionality

import asyncio
import logging
import calendar
from datetime import datetime, timedelta

from backend.db.crud import DatabaseService
from backend.db.database import SessionLocal
from tests.conftest import service

logger = logging.getLogger(__name__)

CHECK_INTERVAL_SECONDS = 5

def next_occurence(remind_at: datetime, recurrence: str
                   ) -> datetime | None:
    """ Calculate the next occurence of a recurring reminder.
    Returns None for one-time reminders."""
    if recurrence == "daily":
        return remind_at + timedelta(days=1)
    if recurrence == "weekly":
        return remind_at + timedelta(days=7)
    if recurrence == "monthly":
        month = remind_at.month + 1
        year = remind_at.year
        if month == 13:
            month = 1
            year += 1
        #Prevnet dates like January 31 from becoming invalid
        day = min(remind_at.day, calendar.monthrange(year, month)[1])
        return remind_at.replace(year=year, month=month, day=day)
    return None  # For "once" or unrecognized recurrence types


# Function to process due reminders and mark them as triggered
def process_due_reminders(db, now=None) -> list:
    service = DatabaseService(db)
    due = service.get_due_reminders(now=now)
    for reminder in due:
        if reminder.recurrence == "once":
            #One time reminders are permanently triggered
            service.mark_triggered(reminder.id)
        else:
            # Recurring reminders remain active and recienve a new remind_at date for their next occurence.
            reminder.alert_ready = True
            reminder.is_acknowledged = False
            reminder.remind_at = next_occurence(reminder.remind_at, reminder.recurrence,)
            db.commit()
        logger.info("Reminder triggered: %s", reminder.message)
    return due

# Function to check for due reminders once and return the count of due reminders
def _check_once() -> int:
    db = SessionLocal()
    try:
        due = process_due_reminders(db)
        return len(due)
    finally:
        db.close()

# Asynchronous loop to continuously check for due reminders at regular intervals
async def reminder_loop():
    while True:
        try:
            await asyncio.to_thread(_check_once)
        except Exception:
            logger.exception("Error checking reminders")
        await asyncio.sleep(CHECK_INTERVAL_SECONDS)