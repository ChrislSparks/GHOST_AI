import asyncio
import logging
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from contextlib import asynccontextmanager
from backend.api import chat, history, voice, reminders, settings, wakeword, tasks, privacy
from backend.db.database import init_db, SessionLocal
from backend.scheduler import reminder_loop
from backend.task_runner import recover_interrupted_tasks


logging.basicConfig(level=logging.INFO)


class HidePolling(logging.Filter):
    """Hide the reminder check that runs every few seconds, so it doesn't flood the terminal."""

    def filter(self, record):
        message = record.getMessage()
        return "/reminders/alerts" not in message and "GET /tasks/" not in message


logging.getLogger("uvicorn.access").addFilter(HidePolling())


# Initialize the database if it does not exist yet
@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    db = SessionLocal()
    try:
        recover_interrupted_tasks(db)
    finally:
        db.close()
    task = asyncio.create_task(reminder_loop())
    yield
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


app = FastAPI(title="G.H.O.S.T.", lifespan=lifespan)


# Make the browser check for updated HTML/CSS/JS on every load (a quick "304 Not Modified"
# when nothing changed). Without this, browsers can keep running old copies of the JS files
# after someone pulls new code, which breaks the page in confusing ways.
@app.middleware("http")
async def always_revalidate_frontend(request, call_next):
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.endswith((".html", ".js", ".css")):
        response.headers["Cache-Control"] = "no-cache"
    return response

app.include_router(chat.router)
app.include_router(history.router)
app.include_router(voice.router)
app.include_router(reminders.router)
app.include_router(settings.router)
app.include_router(wakeword.router)
app.include_router(tasks.router)
app.include_router(privacy.router)
@app.get("/health")
def health():
    return {"status": "Ghost online"}


# Serve the web frontend at http://127.0.0.1:8000/
# Keep this LAST so it doesn't hide the API routes above.
FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"
app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")