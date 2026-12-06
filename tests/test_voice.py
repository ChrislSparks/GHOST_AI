# G.H.O.S.T. - Voice Tests (speech-to-text, text-to-speech, and the /voice API)
# Gemini is replaced with fake clients so tests run offline and cost nothing.

import struct

import pytest
from fastapi.testclient import TestClient

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.db import models  # noqa: F401 (registers the tables)
from backend.db.database import Base, get_db
from backend.main import app
from backend.gemini_retry import GeminiBusyError
from backend.voice.stt import SpeechToText, get_stt
from backend.voice.tts import TextToSpeech, get_tts, pcm_to_wav, to_wav


# ---------------------------------------------------------------------------
# Fakes
# ---------------------------------------------------------------------------
class Obj:
    def __init__(self, **kw):
        self.__dict__.update(kw)


def audio_response(data, mime_type):
    part = Obj(inline_data=Obj(data=data, mime_type=mime_type))
    return Obj(candidates=[Obj(content=Obj(parts=[part]))])


class FakeModels:
    def __init__(self, result=None, errors=None):
        self.result = result
        self.errors = list(errors or [])
        self.calls = []

    def generate_content(self, model, contents, config=None):
        self.calls.append({"model": model, "contents": contents, "config": config})
        if self.errors:
            raise self.errors.pop(0)
        return self.result


class FakeClient:
    def __init__(self, result=None, errors=None):
        self.models = FakeModels(result, errors)


class GeminiError(Exception):
    def __init__(self, code):
        super().__init__(f"{code} error")
        self.code = code


PCM = b"\x01\x00\x02\x00" * 100


# ---------------------------------------------------------------------------
# Speech to text
# ---------------------------------------------------------------------------
class TestSpeechToText:

    def test_returns_clean_text(self):
        client = FakeClient(Obj(text="  What's the weather?  \n"))
        stt = SpeechToText(client=client, model="test-model")
        assert stt.transcribe(b"audio-bytes", "audio/wav") == "What's the weather?"

    def test_sends_audio_and_mime_type(self):
        client = FakeClient(Obj(text="hi"))
        SpeechToText(client=client, model="test-model").transcribe(b"abc", "audio/wav")
        part = client.models.calls[0]["contents"][0]["parts"][0]
        assert part["inline_data"] == {"mime_type": "audio/wav", "data": b"abc"}

    def test_no_speech_returns_empty_string(self):
        client = FakeClient(Obj(text=None))
        assert SpeechToText(client=client).transcribe(b"abc") == ""

    @pytest.mark.parametrize("bad", [b"", None, "text"])
    def test_invalid_audio_raises(self, bad):
        with pytest.raises(ValueError):
            SpeechToText(client=FakeClient()).transcribe(bad)

    def test_too_long_audio_raises(self):
        with pytest.raises(ValueError, match="too long"):
            SpeechToText(client=FakeClient()).transcribe(b"0" * (10 * 1024 * 1024 + 1))


# ---------------------------------------------------------------------------
# Text to speech
# ---------------------------------------------------------------------------
class TestTextToSpeech:

    def test_raw_pcm_is_wrapped_in_wav(self):
        client = FakeClient(audio_response(PCM, "audio/L16;codec=pcm;rate=24000"))
        wav = TextToSpeech(client=client, model="m", voice="Puck").synthesize("Hello")
        assert wav[:4] == b"RIFF" and wav[8:12] == b"WAVE"
        assert struct.unpack("<I", wav[24:28])[0] == 24000
        assert wav.endswith(PCM)

    def test_wav_from_gemini_is_passed_through(self):
        existing = pcm_to_wav(PCM, 24000)
        client = FakeClient(audio_response(existing, "audio/wav"))
        assert TextToSpeech(client=client).synthesize("Hello") == existing

    def test_uses_chosen_voice(self):
        client = FakeClient(audio_response(PCM, "audio/L16;rate=24000"))
        TextToSpeech(client=client, voice="Achird").synthesize("Hello")
        assert client.models.calls[0]["config"]["speech_config"]["voice_config"]["voice"] == "Achird"

    def test_falls_back_to_old_format_on_400(self):
        client = FakeClient(audio_response(PCM, "audio/L16;rate=24000"), errors=[GeminiError(400)])
        wav = TextToSpeech(client=client, voice="Puck").synthesize("Hello")
        assert wav[:4] == b"RIFF"
        old_config = client.models.calls[1]["config"]["speech_config"]["voice_config"]
        assert old_config == {"prebuilt_voice_config": {"voice_name": "Puck"}}

    def test_busy_retries_then_uses_backup_model(self):
        client = FakeClient(audio_response(PCM, "audio/L16;rate=24000"), errors=[GeminiError(503)] * 3)
        tts = TextToSpeech(client=client, model="main-tts", fallback_model="backup-tts", sleep=lambda s: None)
        assert tts.synthesize("Hello")[:4] == b"RIFF"
        assert [c["model"] for c in client.models.calls] == ["main-tts"] * 3 + ["backup-tts"]

    def test_gives_up_when_everything_is_busy(self):
        client = FakeClient(errors=[GeminiError(503)] * 10)
        tts = TextToSpeech(client=client, model="main-tts", fallback_model="backup-tts", sleep=lambda s: None)
        with pytest.raises(GeminiBusyError):
            tts.synthesize("Hello")
        assert len(client.models.calls) == 6

    @pytest.mark.parametrize("bad", ["", "   ", None, 5])
    def test_invalid_text_raises(self, bad):
        with pytest.raises(ValueError):
            TextToSpeech(client=FakeClient()).synthesize(bad)

    def test_long_text_is_trimmed(self):
        client = FakeClient(audio_response(PCM, "audio/L16;rate=24000"))
        TextToSpeech(client=client).synthesize("a" * 5000)
        sent = client.models.calls[0]["contents"][0]["parts"][0]["text"]
        assert len(sent) == 1500

    def test_to_wav_reads_sample_rate(self):
        wav = to_wav(PCM, "audio/L16;codec=pcm;rate=16000")
        assert struct.unpack("<I", wav[24:28])[0] == 16000


# ---------------------------------------------------------------------------
# /voice API
# ---------------------------------------------------------------------------
@pytest.fixture
def api():
    # In-memory database so /voice/speak can read settings without touching ghost.db
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    TestSession = sessionmaker(bind=engine, autoflush=False)

    def override_get_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    yield TestClient(app)
    app.dependency_overrides.clear()
    engine.dispose()


def use(stt=None, tts=None):
    if stt:
        app.dependency_overrides[get_stt] = lambda: stt
    if tts:
        app.dependency_overrides[get_tts] = lambda: tts


class TestVoiceApi:

    def test_transcribe_returns_text(self, api):
        use(stt=SpeechToText(client=FakeClient(Obj(text="Hello Ghost"))))
        res = api.post("/voice/transcribe", content=b"audio", headers={"Content-Type": "audio/wav"})
        assert res.status_code == 200
        assert res.json() == {"text": "Hello Ghost"}

    def test_transcribe_empty_body_returns_400(self, api):
        use(stt=SpeechToText(client=FakeClient(Obj(text="x"))))
        res = api.post("/voice/transcribe", content=b"", headers={"Content-Type": "audio/wav"})
        assert res.status_code == 400

    def test_transcribe_silence_returns_422(self, api):
        use(stt=SpeechToText(client=FakeClient(Obj(text=""))))
        res = api.post("/voice/transcribe", content=b"audio", headers={"Content-Type": "audio/wav"})
        assert res.status_code == 422

    def test_transcribe_busy_returns_503(self, api):
        use(stt=SpeechToText(client=FakeClient(errors=[GeminiError(503)] * 10), sleep=lambda s: None))
        res = api.post("/voice/transcribe", content=b"audio", headers={"Content-Type": "audio/wav"})
        assert res.status_code == 503

    def test_speak_returns_wav(self, api):
        use(tts=TextToSpeech(client=FakeClient(audio_response(PCM, "audio/L16;rate=24000"))))
        res = api.post("/voice/speak", json={"text": "Hello"})
        assert res.status_code == 200
        assert res.headers["content-type"] == "audio/wav"
        assert res.content[:4] == b"RIFF"

    def test_speak_empty_text_returns_400(self, api):
        use(tts=TextToSpeech(client=FakeClient()))
        assert api.post("/voice/speak", json={"text": " "}).status_code == 400

    def test_speak_rate_limited_returns_503(self, api):
        use(tts=TextToSpeech(client=FakeClient(errors=[GeminiError(429)]), sleep=lambda s: None))
        assert api.post("/voice/speak", json={"text": "Hello"}).status_code == 503


class TestTranscribeSpeed:

    def test_asks_for_minimal_thinking(self):
        client = FakeClient(Obj(text="hi"))
        SpeechToText(client=client).transcribe(b"abc")
        assert client.models.calls[0]["config"] == {"thinking_config": {"thinking_level": "minimal"}}

    def test_retries_without_setting_if_model_rejects_it(self):
        client = FakeClient(Obj(text="hi"), errors=[GeminiError(400)])
        assert SpeechToText(client=client).transcribe(b"abc") == "hi"
        assert client.models.calls[1]["config"] is None

    def test_busy_retries_then_uses_backup_model(self):
        client = FakeClient(Obj(text="hi"), errors=[GeminiError(503)] * 3)
        stt = SpeechToText(client=client, model="lite", fallback_model="flash", sleep=lambda s: None)
        assert stt.transcribe(b"abc") == "hi"
        assert [c["model"] for c in client.models.calls] == ["lite", "lite", "lite", "flash"]

    def test_rate_limit_switches_model_right_away(self):
        client = FakeClient(Obj(text="hi"), errors=[GeminiError(429)])
        stt = SpeechToText(client=client, model="lite", fallback_model="flash", sleep=lambda s: None)
        assert stt.transcribe(b"abc") == "hi"
        assert [c["model"] for c in client.models.calls] == ["lite", "flash"]


class TestSpokenName:

    @pytest.mark.parametrize("text, spoken", [
        ("I'm G.H.O.S.T., your assistant.", "I'm Ghost, your assistant."),
        ("I'm G.H.O.S.T. How can I help?", "I'm Ghost. How can I help?"),
        ("G.H.O.S.T. is online", "Ghost is online"),
        ("Call me GHOST", "Call me Ghost"),
        ("Hello, I'm G.H.O.S.T.", "Hello, I'm Ghost."),
        ("The host is ready", "The host is ready"),
    ])
    def test_name_is_spoken_as_a_word(self, text, spoken):
        from backend.voice.tts import for_speech
        assert for_speech(text) == spoken

    def test_synthesize_sends_spoken_name(self):
        client = FakeClient(audio_response(PCM, "audio/L16;rate=24000"))
        TextToSpeech(client=client).synthesize("I'm G.H.O.S.T. Ready.")
        assert client.models.calls[0]["contents"][0]["parts"][0]["text"] == "I'm Ghost. Ready."

    def test_speak_uses_voice_from_settings(self, api):
        tts = TextToSpeech(client=FakeClient(audio_response(PCM, "audio/L16;rate=24000")), voice="Puck")
        use(tts=tts)
        assert api.put("/settings", json={"voice_name": "Achird"}).status_code == 200
        api.post("/voice/speak", json={"text": "Hello"})
        sent = tts.client.models.calls[0]["config"]["speech_config"]["voice_config"]["voice"]
        assert sent == "Achird"

    def test_speak_preview_voice_overrides_settings(self, api):
        tts = TextToSpeech(client=FakeClient(audio_response(PCM, "audio/L16;rate=24000")), voice="Puck")
        use(tts=tts)
        api.post("/voice/speak", json={"text": "Hello", "voice": "Zephyr"})
        assert tts.client.models.calls[0]["config"]["speech_config"]["voice_config"]["voice"] == "Zephyr"

    def test_speak_unknown_voice_returns_400(self, api):
        use(tts=TextToSpeech(client=FakeClient()))
        assert api.post("/voice/speak", json={"text": "Hi", "voice": "NotAVoice"}).status_code == 400

# ---------------------------------------------------------------------------
# Timeouts: a slow model is skipped instead of waited on
# ---------------------------------------------------------------------------
class ReadTimeout(Exception):
    """Stands in for the HTTP library's timeout error."""


class TestTimeouts:

    def test_timeout_switches_to_backup_without_retrying(self):
        client = FakeClient(Obj(text="hi"), errors=[ReadTimeout("timed out")])
        waits = []
        stt = SpeechToText(client=client, model="lite", fallback_model="flash", sleep=waits.append)
        assert stt.transcribe(b"abc") == "hi"
        assert [c["model"] for c in client.models.calls] == ["lite", "flash"]
        assert waits == []  # no waiting between a timeout and the backup

    def test_timeout_everywhere_raises_busy_error(self):
        client = FakeClient(errors=[ReadTimeout("timed out"), ReadTimeout("timed out")])
        stt = SpeechToText(client=client, model="lite", fallback_model="flash", sleep=lambda s: None)
        with pytest.raises(GeminiBusyError, match="too long"):
            stt.transcribe(b"abc")

    def test_builtin_timeout_error_is_recognized(self):
        from backend.gemini_retry import is_timeout
        assert is_timeout(TimeoutError())
        assert is_timeout(ReadTimeout("x"))
        assert not is_timeout(ValueError("bad request"))

    def test_transcribe_timeout_returns_503(self, api):
        use(stt=SpeechToText(client=FakeClient(errors=[ReadTimeout("timed out")] * 2), sleep=lambda s: None))
        res = api.post("/voice/transcribe", content=b"audio", headers={"Content-Type": "audio/wav"})
        assert res.status_code == 503

# ---------------------------------------------------------------------------
# Startup greeting ("Ghost online. Welcome back, Alex.")
# ---------------------------------------------------------------------------
class TestBootLine:

    @pytest.fixture(autouse=True)
    def temp_cache(self, tmp_path, monkeypatch):
        from backend.api import voice as voice_api
        monkeypatch.setattr(voice_api, "BOOT_CACHE_DIR", tmp_path / "cache")

    def spoken_text(self, tts):
        return tts.client.models.calls[-1]["contents"][0]["parts"][0]["text"]

    def test_default_greeting(self, api):
        tts = TextToSpeech(client=FakeClient(audio_response(PCM, "audio/L16;rate=24000")), voice="Puck")
        use(tts=tts)
        res = api.get("/voice/boot-line")
        assert res.status_code == 200
        assert res.headers["content-type"] == "audio/wav"
        assert self.spoken_text(tts) == "Ghost online. All systems ready."

    def test_greeting_uses_display_name_and_voice(self, api):
        tts = TextToSpeech(client=FakeClient(audio_response(PCM, "audio/L16;rate=24000")), voice="Puck")
        use(tts=tts)
        api.put("/settings", json={"display_name": "Alex", "voice_name": "Achird"})
        api.get("/voice/boot-line")
        assert self.spoken_text(tts) == "Ghost online. Welcome back, Alex."
        assert tts.client.models.calls[-1]["config"]["speech_config"]["voice_config"]["voice"] == "Achird"

    def test_greeting_is_saved_and_reused(self, api):
        tts = TextToSpeech(client=FakeClient(audio_response(PCM, "audio/L16;rate=24000")))
        use(tts=tts)
        first = api.get("/voice/boot-line").content
        second = api.get("/voice/boot-line").content
        assert first == second
        assert len(tts.client.models.calls) == 1  # Gemini only called the first time

    def test_new_name_makes_a_new_greeting(self, api):
        tts = TextToSpeech(client=FakeClient(audio_response(PCM, "audio/L16;rate=24000")))
        use(tts=tts)
        api.get("/voice/boot-line")
        api.put("/settings", json={"display_name": "Chris"})
        api.get("/voice/boot-line")
        assert len(tts.client.models.calls) == 2
        assert self.spoken_text(tts) == "Ghost online. Welcome back, Chris."

    def test_gemini_down_returns_503(self, api):
        use(tts=TextToSpeech(client=FakeClient(errors=[GeminiError(503)] * 10), sleep=lambda s: None))
        assert api.get("/voice/boot-line").status_code == 503