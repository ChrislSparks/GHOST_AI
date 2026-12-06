# G.H.O.S.T. - Voice API
# POST /voice/transcribe : send recorded audio (raw body), get back the text
# POST /voice/speak      : send text, get back WAV audio of G.H.O.S.T. speaking
# GET  /voice/boot-line  : the spoken startup greeting ("Ghost online. Welcome back, Alex.")

import hashlib
import logging
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.core.personality import VOICES
from backend.db.crud import DatabaseService
from backend.db.database import get_db

from backend.gemini_retry import GeminiBusyError
from backend.timing import timed
from backend.voice.stt import SpeechToText, get_stt
from backend.voice.tts import TextToSpeech, get_tts

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/voice", tags=["voice"])


class TranscribeOut(BaseModel):
    text: str


class SpeakIn(BaseModel):
    text: str
    voice: str | None = None  # leave empty to use the voice chosen on the settings page


def gemini_error(e: Exception) -> HTTPException:
    code = getattr(e, "code", None)
    if code == 429:
        return HTTPException(status_code=503, detail="Free-tier voice limit reached. Try again in a minute.")
    if isinstance(e, GeminiBusyError) or code in (500, 503, 504):
        return HTTPException(status_code=503, detail="Gemini is overloaded right now. Try again in a moment.")
    return HTTPException(status_code=502, detail=f"Voice error: {e}")


@router.post("/transcribe", response_model=TranscribeOut)
async def transcribe(request: Request, stt: SpeechToText = Depends(get_stt)):
    audio = await request.body()
    mime_type = request.headers.get("content-type", "audio/wav").split(";")[0]

    try:
        # Run the slow Gemini call in a worker thread so the server stays responsive
        with timed("transcribe (Gemini)", audio_kb=len(audio) // 1024):
            text = await run_in_threadpool(stt.transcribe, audio, mime_type)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.warning("Transcription failed: %s", e)
        raise gemini_error(e)

    if not text:
        raise HTTPException(status_code=422, detail="Didn't catch that. Try speaking again.")
    return TranscribeOut(text=text)


@router.post("/speak")
def speak(body: SpeakIn, tts: TextToSpeech = Depends(get_tts), db: Session = Depends(get_db)):
    voice = body.voice or DatabaseService(db).get_settings().voice_name
    if voice and voice not in VOICES:
        raise HTTPException(status_code=400, detail=f"Unknown voice: {voice}")

    try:
        with timed("speech (Gemini)", chars=len(body.text)):
            audio = tts.synthesize(body.text, voice)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.warning("Speech generation failed: %s", e)
        raise gemini_error(e)

    return Response(content=audio, media_type="audio/wav")


# ---------------------------------------------------------------------------
# Startup greeting
# Generated once per voice + name and saved to disk, so it plays instantly at boot
# without calling Gemini every time (faster, and saves free-tier quota).
# ---------------------------------------------------------------------------
BOOT_CACHE_DIR = Path(__file__).resolve().parent.parent / "voice" / "cache"
DEFAULT_NAME = "user"


def boot_line_text(display_name: str | None) -> str:
    name = (display_name or "").strip()
    if name and name.lower() != DEFAULT_NAME:
        return f"Ghost online. Welcome back, {name}."
    return "Ghost online. All systems ready."


@router.get("/boot-line")
def boot_line(tts: TextToSpeech = Depends(get_tts), db: Session = Depends(get_db)):
    settings = DatabaseService(db).get_settings()
    voice = settings.voice_name or tts.voice
    text = boot_line_text(settings.display_name)

    key = hashlib.sha1(f"{voice}|{text}".encode()).hexdigest()[:16]
    cached = BOOT_CACHE_DIR / f"boot_{key}.wav"
    if cached.exists():
        return Response(content=cached.read_bytes(), media_type="audio/wav")

    try:
        with timed("boot greeting (Gemini, first time only)", chars=len(text)):
            audio = tts.synthesize(text, voice)
    except Exception as e:
        logger.warning("Boot greeting failed: %s", e)
        raise gemini_error(e)

    try:
        BOOT_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        cached.write_bytes(audio)
    except OSError as e:
        logger.warning("Couldn't save boot greeting: %s", e)  # still play it this time

    return Response(content=audio, media_type="audio/wav")