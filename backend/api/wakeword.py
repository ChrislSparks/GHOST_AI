# G.H.O.S.T. - Hands-free wake word API
# GET /wakeword/config  : can hands-free run on this computer? (and which phrase)
# WS  /wakeword/listen  : the page streams mic audio (16 kHz, 16-bit mono, raw bytes);
#                          the server replies {"event": "wake"} when the wake word is heard.
#                          Sending the text "reset" clears recent audio (used after G.H.O.S.T. talks).
# Audio is only processed in memory on this computer and never saved or sent anywhere.

import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool

from backend.voice import wakeword as engine

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/wakeword", tags=["wake word"])


def create_detector():
    """Separate function so tests can swap in a fake detector."""
    return engine.WakeWordDetector()


@router.get("/config")
def wakeword_config():
    return engine.status()


@router.websocket("/listen")
async def listen(ws: WebSocket):
    await ws.accept()

    info = engine.status()
    if not info["available"]:
        await ws.send_json({"event": "error", "detail": "Hands-free isn't set up: " + ", ".join(info["missing"])})
        await ws.close()
        return

    try:
        detector = await run_in_threadpool(create_detector)  # loading the model takes a moment
    except Exception as e:
        logger.warning("Wake word model failed to load: %s", e)
        await ws.send_json({"event": "error", "detail": f"Wake word model failed to load: {e}"})
        await ws.close()
        return

    await ws.send_json({"event": "ready", "phrase": info["phrase"]})
    try:
        while True:
            message = await ws.receive()
            if message.get("type") == "websocket.disconnect":
                break
            if message.get("text") == "reset":
                detector.reset()
                continue
            audio = message.get("bytes")
            if not audio:
                continue
            score = await run_in_threadpool(detector.feed, audio)
            if score is not None:
                logger.info("Wake word heard (score %.2f)", score)
                await ws.send_json({"event": "wake", "score": round(score, 3)})
    except WebSocketDisconnect:
        pass
    