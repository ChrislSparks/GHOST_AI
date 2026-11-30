# G.H.O.S.T. - Chat API
# POST /chat: send a message, get a reply. Conversations are saved to the database
# so G.H.O.S.T. remembers earlier messages in the same conversation.

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.db.crud import DatabaseService
from backend.db.database import get_db
from backend.llm import GeminiBusyError, GhostLLM, get_llm

router = APIRouter(tags=["chat"])

# How many earlier messages are sent to Gemini as context (keeps free-tier usage low)
HISTORY_LIMIT = 20


class ChatIn(BaseModel):
    message: str
    conversation_id: int | None = None  # leave empty to start a new conversation
    input_type: str = "text"            # "text" or "voice"


class ChatOut(BaseModel):
    conversation_id: int
    reply: str


@router.post("/chat", response_model=ChatOut)
def chat(body: ChatIn, db: Session = Depends(get_db), llm: GhostLLM = Depends(get_llm)):
    service = DatabaseService(db)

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

    try:
        reply = llm.ask(body.message, history)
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
