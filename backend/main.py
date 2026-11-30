import asyncio
import logging

from fastapi import FastAPI

from contextlib import asynccontextmanager
from backend.api import chat, history
from backend.db.database import init_db
from backend.scheduler import reminder_loop

logging.basicConfig(level=logging.INFO)


# Initialize the database if it does not exist yet
@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    task = asyncio.create_task(reminder_loop())
    yield
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


app = FastAPI(title="G.H.O.S.T.", lifespan=lifespan)

app.include_router(chat.router)
app.include_router(history.router)


@app.get("/health")
def health():
    return {"status": "Ghost online"}