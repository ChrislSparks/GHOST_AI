from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from backend.db.crud import DatabaseService
from backend.db.database import get_db
from backend.db.models import Reminder


router = APIRouter(
    prefix="/reminders",
    tags=["reminders"],
)


class ReminderIn(BaseModel):
    message: str
    remind_at: datetime
    recurrence: str = "once"


class ReminderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    message: str
    remind_at: datetime
    recurrence: str
    is_triggered: bool
    is_acknowledged: bool


@router.post("", response_model=ReminderOut)
def create_reminder(
    body: ReminderIn,
    db: Session = Depends(get_db),
):
    service = DatabaseService(db)

    try:
        reminder = service.create_reminder(
            message=body.message,
            remind_at=body.remind_at,
            recurrence=body.recurrence,
        )
    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error),
        )

    return reminder


@router.get("", response_model=list[ReminderOut])
def list_reminders(
    db: Session = Depends(get_db),
):
    service = DatabaseService(db)
    return service.get_active_reminders()


@router.get("/alerts", response_model=list[ReminderOut])
def get_pending_alerts(
    db: Session = Depends(get_db),
):
    service = DatabaseService(db)
    return service.get_pending_alerts()


@router.post(
    "/{reminder_id}/acknowledge",
    response_model=ReminderOut,
)
def acknowledge_reminder(
    reminder_id: int,
    db: Session = Depends(get_db),
):
    service = DatabaseService(db)

    try:
        reminder = service.acknowledge_reminder(reminder_id)
    except ValueError as error:
        raise HTTPException(
            status_code=404,
            detail=str(error),
        )

    return reminder


@router.delete("/{reminder_id}")
def delete_reminder(
    reminder_id: int,
    db: Session = Depends(get_db),
):
    reminder = db.get(Reminder, reminder_id)

    if reminder is None:
        raise HTTPException(
            status_code=404,
            detail="Reminder not found.",
        )

    db.delete(reminder)
    db.commit()

    return {"status": "deleted"}