# G.H.O.S.T. - Conversation History API

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.db.crud import DatabaseService
from backend.db.database import get_db

router = APIRouter(prefix="/conversations", tags=["history"])


class MessageOut(BaseModel):
    role: str
    content: str
    input_type: str
    created_at: datetime


class ConversationSummary(BaseModel):
    conversation_id: int
    title: str
    created_at: datetime
    last_activity: datetime
    message_count: int
    voice_count: int
    preview: str


class RenameIn(BaseModel):
    title: str


class ConversationOut(BaseModel):
    conversation_id: int
    title: str
    messages: list[MessageOut]


@router.get("", response_model=list[ConversationSummary])
def list_conversations(q: str | None = None, db: Session = Depends(get_db)):
    """All conversations, most recently active first. ?q= searches titles and messages."""
    return [
        ConversationSummary(
            conversation_id=row["conversation"].id,
            title=row["conversation"].title,
            created_at=row["conversation"].created_at,
            last_activity=row["last_activity"],
            message_count=row["message_count"],
            voice_count=row["voice_count"],
            preview=row["preview"],
        )
        for row in DatabaseService(db).list_conversations(search=q)
    ]


@router.get("/{conversation_id}", response_model=ConversationOut)
def get_conversation(conversation_id: int, db: Session = Depends(get_db)):
    service = DatabaseService(db)
    conversation = service.get_conversation(conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")

    return ConversationOut(
        conversation_id=conversation.id,
        title=conversation.title,
        messages=[
            MessageOut(role=m.role, content=m.content, input_type=m.input_type, created_at=m.created_at)
            for m in service.get_messages(conversation_id)
        ],
    )


@router.delete("/{conversation_id}")
def delete_conversation(conversation_id: int, db: Session = Depends(get_db)):
    if not DatabaseService(db).delete_conversation(conversation_id):
        raise HTTPException(status_code=404, detail="Conversation not found")
    return {"conversation_id": conversation_id, "status": "deleted"}


@router.patch("/{conversation_id}")
def rename_conversation(conversation_id: int, body: RenameIn, db: Session = Depends(get_db)):
    try:
        conversation = DatabaseService(db).rename_conversation(conversation_id, body.title)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return {"conversation_id": conversation.id, "title": conversation.title}
