# G.H.O.S.T. - Wake word tests (openWakeWord detector + /wakeword API)
# A fake model stands in for openWakeWord, so these run without it installed.

import pytest

np = pytest.importorskip("numpy")

from fastapi.testclient import TestClient

from backend.api import wakeword as wake_api
from backend.main import app
from backend.voice import wakeword as engine
from backend.voice.wakeword import FRAME_SAMPLES, WakeWordDetector, phrase_for


class FakeModel:
    """Scores frames by their loudness: silence = 0.0, loud = 0.9."""

    def __init__(self):
        self.frames = 0
        self.resets = 0

    def predict(self, frame):
        assert frame.dtype == np.int16 and len(frame) == FRAME_SAMPLES
        self.frames += 1
        return {"hey_jarvis": 0.9 if np.abs(frame).mean() > 1000 else 0.0}

    def reset(self):
        self.resets += 1


class FakeClock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


def audio(frames, loud=False):
    value = 5000 if loud else 0
    return np.full(frames * FRAME_SAMPLES, value, dtype=np.int16).tobytes()


# ---------------------------------------------------------------------------
# Detector
# ---------------------------------------------------------------------------
class TestDetector:

    def make(self):
        model, clock = FakeModel(), FakeClock()
        return WakeWordDetector(model=model, threshold=0.5, cooldown=2.0, clock=clock), model, clock

    def test_silence_is_not_a_wake_word(self):
        detector, model, _ = self.make()
        assert detector.feed(audio(5)) is None
        assert model.frames == 5

    def test_wake_word_is_detected(self):
        detector, _, _ = self.make()
        assert detector.feed(audio(1, loud=True)) == pytest.approx(0.9)

    def test_partial_frames_are_buffered(self):
        detector, model, _ = self.make()
        chunk = audio(1, loud=True)
        assert detector.feed(chunk[:1000]) is None   # not a full 80 ms frame yet
        assert model.frames == 0
        assert detector.feed(chunk[1000:]) == pytest.approx(0.9)

    def test_odd_byte_count_is_safe(self):
        detector, _, _ = self.make()
        assert detector.feed(b"\x01\x02\x03") is None

    def test_cooldown_prevents_double_trigger(self):
        detector, _, clock = self.make()
        assert detector.feed(audio(1, loud=True)) is not None
        clock.now += 0.5
        assert detector.feed(audio(1, loud=True)) is None
        clock.now += 2.0
        assert detector.feed(audio(1, loud=True)) is not None

    def test_detection_and_reset_clear_the_model(self):
        detector, model, _ = self.make()
        detector.feed(audio(1, loud=True))
        detector.reset()
        assert model.resets == 2
        assert len(detector.buffer) == 0


class TestPhrase:

    @pytest.mark.parametrize("name, phrase", [
        ("hey_jarvis", "Hey Jarvis"),
        ("hey_jarvis_v0.1", "Hey Jarvis"),
        ("backend/voice/wakeword_models/hey_ghost.onnx", "Hey Ghost"),
        ("Hey-Ghost.onnx", "Hey Ghost"),
    ])
    def test_phrase_from_model_name(self, name, phrase):
        assert phrase_for(name) == phrase


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------
@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(engine, "status", lambda: {"available": True, "phrase": "Hey Jarvis"})
    model = FakeModel()
    monkeypatch.setattr(wake_api, "create_detector", lambda: WakeWordDetector(model=model, threshold=0.5))
    test_client = TestClient(app)
    test_client.model = model
    return test_client


class TestWakewordApi:

    def test_config_when_not_installed(self, monkeypatch):
        monkeypatch.setattr(engine, "status", lambda: {"available": False, "phrase": "Hey Jarvis",
                                                       "missing": ["pip install openwakeword"]})
        data = TestClient(app).get("/wakeword/config").json()
        assert data["available"] is False and data["missing"] == ["pip install openwakeword"]

    def test_config_when_ready(self, client):
        assert client.get("/wakeword/config").json() == {"available": True, "phrase": "Hey Jarvis"}

    def test_stream_detects_wake_word(self, client):
        with client.websocket_connect("/wakeword/listen") as ws:
            assert ws.receive_json() == {"event": "ready", "phrase": "Hey Jarvis"}
            ws.send_bytes(audio(3))                 # silence: no message
            ws.send_bytes(audio(1, loud=True))      # "Hey Jarvis"
            assert ws.receive_json() == {"event": "wake", "score": 0.9}

    def test_reset_message_clears_audio(self, client):
        with client.websocket_connect("/wakeword/listen") as ws:
            ws.receive_json()
            ws.send_bytes(audio(1, loud=True)[:1000])
            ws.send_text("reset")
            ws.send_bytes(audio(1, loud=True))
            assert ws.receive_json()["event"] == "wake"
        assert client.model.resets >= 1

    def test_stream_reports_missing_setup(self, monkeypatch):
        monkeypatch.setattr(engine, "status", lambda: {"available": False, "phrase": "Hey Jarvis",
                                                       "missing": ["pip install openwakeword"]})
        with TestClient(app).websocket_connect("/wakeword/listen") as ws:
            msg = ws.receive_json()
            assert msg["event"] == "error" and "pip install openwakeword" in msg["detail"]
