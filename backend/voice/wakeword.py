# G.H.O.S.T. - Wake word detection ("Hey Jarvis" now, a custom "Hey Ghost" later)
# Uses openWakeWord (free, open source, runs on this computer). Optional:
#   pip install openwakeword
#   python -c "import openwakeword.utils as u; u.download_models()"
#
# Pick the wake word in .env:
#   GHOST_WAKE_WORD=hey_jarvis                                  (built in)
#   GHOST_WAKE_WORD=backend/voice/wakeword_models/hey_ghost.onnx  (a custom model you trained)

import os
import re
import time
from pathlib import Path

import backend.config  # noqa: F401 (loads .env before reading the settings below)

WAKE_WORD = os.getenv("GHOST_WAKE_WORD", "hey_jarvis").strip() or "hey_jarvis"
THRESHOLD = float(os.getenv("GHOST_WAKE_THRESHOLD", "0.5"))  # 0..1, higher = stricter
SAMPLE_RATE = 16000
FRAME_SAMPLES = 1280      # openWakeWord works on 80 ms frames at 16 kHz
COOLDOWN_SECONDS = 2.0    # ignore repeat detections right after one

BUILT_IN = {"alexa", "hey_jarvis", "hey_mycroft", "hey_rhasspy"}


def phrase_for(wake_word: str = WAKE_WORD) -> str:
    """'hey_jarvis' or '.../hey_ghost.onnx' -> 'Hey Jarvis' / 'Hey Ghost'"""
    name = Path(wake_word).stem
    name = re.sub(r"_v\d+(\.\d+)*$", "", name)  # drop version suffixes like _v0.1
    return " ".join(part.capitalize() for part in re.split(r"[_\-\s]+", name) if part)


def status() -> dict:
    """Whether hands-free can run on this computer, and if not, what's missing."""
    phrase = phrase_for()
    try:
        import openwakeword  # noqa: F401
    except ImportError:
        return {"available": False, "phrase": phrase, "missing": ["pip install openwakeword"]}

    if WAKE_WORD not in BUILT_IN and not Path(WAKE_WORD).is_file():
        return {"available": False, "phrase": phrase,
                "missing": [f"the wake word model file {WAKE_WORD}"]}

    return {"available": True, "phrase": phrase}


def load_model(wake_word: str = WAKE_WORD):
    """Load the openWakeWord model (ONNX works on Windows, Mac and Linux)."""
    from openwakeword.model import Model
    try:
        return Model(wakeword_models=[wake_word], inference_framework="onnx")
    except TypeError:  # older openWakeWord versions don't take inference_framework
        return Model(wakeword_models=[wake_word])


class WakeWordDetector:
    """Feed it raw 16 kHz 16-bit mono audio; it tells you when the wake word was said."""

    def __init__(self, model=None, threshold: float = THRESHOLD,
                 cooldown: float = COOLDOWN_SECONDS, clock=time.monotonic):
        import numpy as np
        self.np = np
        self.model = model if model is not None else load_model()
        self.threshold = threshold
        self.cooldown = cooldown
        self.clock = clock
        self.buffer = np.zeros(0, dtype=np.int16)
        self.last_detection = -1e9

    def feed(self, pcm: bytes) -> float | None:
        """Add audio. Returns the confidence score (0..1) if the wake word was heard, else None."""
        np = self.np
        if len(pcm) % 2:
            pcm = pcm[:-1]  # 16-bit samples need an even number of bytes
        if pcm:
            self.buffer = np.concatenate([self.buffer, np.frombuffer(pcm, dtype=np.int16)])

        heard = None
        while len(self.buffer) >= FRAME_SAMPLES:
            frame, self.buffer = self.buffer[:FRAME_SAMPLES], self.buffer[FRAME_SAMPLES:]
            scores = self.model.predict(frame)
            score = max(scores.values()) if scores else 0.0
            now = self.clock()
            if score >= self.threshold and now - self.last_detection >= self.cooldown:
                self.last_detection = now
                heard = float(score)
                self.reset()  # start fresh so the same words don't trigger it twice
                break
        return heard

    def reset(self):
        """Forget recent audio (used after a detection and when listening resumes)."""
        self.buffer = self.np.zeros(0, dtype=self.np.int16)
        if hasattr(self.model, "reset"):
            self.model.reset()
