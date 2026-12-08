import json
from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, computed_field, field_validator
from sqlalchemy.orm import Session

from backend.actions import ACTIONS
from backend.db.crud import DatabaseService
from backend.db.database import get_db
from backend.task_runner import run_task_in_background
from backend.commands.tasks import describe_task_outcome

router = APIRouter(
    prefix="/tasks",
    tags=["tasks"],
)

class TaskIn(BaseModel):
    title: str
    action: str
    parameters: dict = {}

class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    action: str
    parameters: dict
    status: str
    result: str | None
    failure_reason: str | None
    is_acknowledged: bool
    created_at: datetime
    completed_at: datetime | None

    # The database stores parameters as JSON text; send them out as a normal object
    @field_validator("parameters", mode="before")
    @classmethod
    def parse_parameters(cls, value):
        if isinstance(value, str):
            try:
                return json.loads(value)
            except ValueError:
                return {}
        return value

    # The chat wording for this task's current state
    @computed_field
    @property
    def message(self) -> str:
        return describe_task_outcome(self)

# Creates a task and runs it in the background, returning the task's initial state
@router.post("", response_model=TaskOut, status_code=202)
def create_task(
    body: TaskIn,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    service = DatabaseService(db)

    try:
        task = service.create_task(
            title=body.title,
            action=body.action,
            parameters=body.parameters,
        )
    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error),
        )

    background_tasks.add_task(run_task_in_background, task.id)
    return task

# Lists tasks, optionally filtered by status, returning a list of task objects
@router.get("", response_model=list[TaskOut])
def list_tasks(
    status: str | None = None,
    db: Session = Depends(get_db),
):
    service = DatabaseService(db)

    try:
        return service.list_tasks(status)
    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error),
        )

# Lists the names of all supported actions, returning a sorted list of strings
@router.get("/actions", response_model=list[str])
def list_actions():
    return sorted(ACTIONS)

# Finished tasks the user hasn't dismissed yet (for the completion popup)
@router.get("/alerts", response_model=list[TaskOut])
def get_task_alerts(
    db: Session = Depends(get_db),
):
    service = DatabaseService(db)
    return service.get_task_alerts()

# Retrieves a specific task by ID, returning the task object or a 404 error if not found
@router.get("/{task_id}", response_model=TaskOut)
def get_task(
    task_id: int,
    db: Session = Depends(get_db),
):
    service = DatabaseService(db)
    task = service.get_task(task_id)

    if task is None:
        raise HTTPException(
            status_code=404,
            detail="Task not found.",
        )

    return task

# Dismisses a task's alert
@router.post("/{task_id}/acknowledge", response_model=TaskOut)
def acknowledge_task(
    task_id: int,
    db: Session = Depends(get_db),
):
    service = DatabaseService(db)

    try:
        return service.acknowledge_task(task_id)
    except ValueError as error:
        raise HTTPException(
            status_code=404,
            detail=str(error),
        )