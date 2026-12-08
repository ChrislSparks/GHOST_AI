# G.H.O.S.T. - Chat API
# POST /chat: send a message, get a reply. Conversations are saved to the database
# so G.H.O.S.T. remembers earlier messages in the same conversation.

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from datetime import timedelta
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.db.crud import DatabaseService
from backend.db.database import get_db
from backend.llm import GeminiBusyError, GhostLLM, get_llm
from backend.commands.reminders import parse_reminder
from backend.commands.tasks import describe_task_outcome, describe_tasks, parse_task
from backend.core.personality import build_instructions
from backend.timing import timed
from backend.task_runner import run_task_in_background

router = APIRouter(tags=["chat"])

# How many earlier messages are sent to Gemini as context (keeps free-tier usage low)
HISTORY_LIMIT = 20


class ChatIn(BaseModel):
    message: str
    conversation_id: int | None = None  # leave empty to start a new conversation
    input_type: str = "text"            # "text" or "voice"
    timezone_offset_minutes: int = 0


class ChatOut(BaseModel):
    conversation_id: int
    reply: str
    task_id: int | None = None


@router.post("/chat", response_model=ChatOut)
def chat(body: ChatIn, background_tasks: BackgroundTasks, db: Session = Depends(get_db), llm: GhostLLM = Depends(get_llm)):
    service = DatabaseService(db)
    reminder_request = parse_reminder(body.message, timezone_offset_minutes=body.timezone_offset_minutes)

    # Look up an existing conversation, but don't create a new one yet
    conversation = None
    history = []
    if body.conversation_id is not None:
        conversation = service.get_conversation(body.conversation_id)
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        history = [
            {"role": m.role, "content": m.content}
            for m in service.get_messages(conversation.id, limit=HISTORY_LIMIT)
        ]
        # Handle reminder commands before sending the message to Gemini.
    # This ensures reminders are stored even if Gemini is unavailable.
    if reminder_request is not None:
        if "error" in reminder_request:
            reply = reminder_request["error"]

        else:
            try:
                reminder = service.create_reminder(
                    message=reminder_request["message"],
                    remind_at=reminder_request["remind_at"],
                    recurrence=reminder_request["recurrence"],
                )
                local_remind_at = reminder.remind_at + timedelta(minutes=body.timezone_offset_minutes)

                date_part = local_remind_at.strftime("%B %d").replace(" 0", " ")
                time_part = local_remind_at.strftime("%I:%M %p").lstrip("0")
                scheduled_time = f"{date_part} at {time_part}"

                if reminder.recurrence == "once":
                    repeat_text = "one time"
                else:
                    repeat_text = reminder.recurrence

                reply = (
                    f"Reminder set: {reminder.message} — "
                    f"{scheduled_time} local time ({repeat_text})."
                )

            except ValueError as error:
                raise HTTPException(
                    status_code=400,
                    detail=str(error),
                )

        if conversation is None:
            conversation = service.create_conversation(
                title=body.message.strip()[:50]
                or "New conversation"
            )

        service.add_message(
            conversation.id,
            "user",
            body.message.strip(),
            body.input_type,
        )

        service.add_message(
            conversation.id,
            "assistant",
            reply,
        )

        return ChatOut(
            conversation_id=conversation.id,
            reply=reply,
        )
        # Handle task commands (weather, time, summaries, task list) before sending to Gemini.
    # The task runs in the background, so the reply comes back right away.
    task_request = parse_task(
        body.message,
        conversation_id=conversation.id if conversation else None,
    )

    if task_request is not None:
        task_id = None

        if "error" in task_request:
            reply = task_request["error"]

        elif task_request.get("list_tasks"):
            reply = describe_tasks(service.list_tasks())

        else:
            try:
                task = service.create_task(
                    title=task_request["title"],
                    action=task_request["action"],
                    parameters=task_request["parameters"],
                )
            except ValueError as error:
                raise HTTPException(
                    status_code=400,
                    detail=str(error),
                )

            background_tasks.add_task(run_task_in_background, task.id)
            task_id = task.id
            reply = describe_task_outcome(task)

        if conversation is None:
            conversation = service.create_conversation(
                title=body.message.strip()[:50]
                or "New conversation"
            )

        service.add_message(
            conversation.id,
            "user",
            body.message.strip(),
            body.input_type,
        )

        assistant_message = service.add_message(
            conversation.id,
            "assistant",
            reply,
        )

        if task_id is not None:
            service.link_task_message(task_id, assistant_message.id)

        return ChatOut(
            conversation_id=conversation.id,
            reply=reply,
            task_id=task_id,
        )

    try:
        # Apply the user's settings (name, personality, reply length) to this reply
        instructions = build_instructions(service.get_settings())
        with timed("chat reply (Gemini)", history=len(history)):
            reply = llm.ask(body.message, history, instructions)
    except (ValueError, TypeError) as e:
        raise HTTPException(status_code=400, detail=str(e))
    except GeminiBusyError:
        raise HTTPException(status_code=503, detail="G.H.O.S.T. is busy right now. Please try again in a moment.")
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Gemini error: {e}")

    # Only save once Gemini answered, so a failed call leaves nothing behind
    if conversation is None:
        conversation = service.create_conversation(title=body.message.strip()[:50] or "New conversation")

    service.add_message(conversation.id, "user", body.message.strip(), body.input_type)
    service.add_message(conversation.id, "assistant", reply)

    return ChatOut(conversation_id=conversation.id, reply=reply)