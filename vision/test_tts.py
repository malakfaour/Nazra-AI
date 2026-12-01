import io
import wave

import pytest
from fastapi.testclient import TestClient

import api
import tts
from test_ingest_api import FakeAnalyzer, FakeStore


def _wav(seconds=0.1):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(22050)
        w.writeframes(b"\0\0" * int(22050 * seconds))
    return buf.getvalue()


class FakeTTS:
    def __init__(self):
        self.calls = []

    def synthesize(self, text, language="en"):
        self.calls.append((text, language))
        return _wav()


class MissingVoice:
    def synthesize(self, text, language="en"):
        raise tts.TTSUnavailable("voice file not found")


def _client(tmp_path, engine):
    return TestClient(api.create_app(FakeAnalyzer(), FakeStore(), tmp_path, tts=engine))


def test_tts_returns_a_wav(tmp_path):
    engine = FakeTTS()
    r = _client(tmp_path, engine).post("/tts", json={"text": "I saw the chair", "language": "en"})
    assert r.status_code == 200 and r.headers["content-type"] == "audio/wav"
    assert r.content[:4] == b"RIFF"
    assert engine.calls == [("I saw the chair", "en")]


def test_tts_keeps_arabic_text_intact(tmp_path):
    engine = FakeTTS()
    text = "رأيت الكرسي"
    assert _client(tmp_path, engine).post("/tts", json={"text": text, "language": "ar"}).status_code == 200
    assert engine.calls == [(text, "ar")]


def test_tts_rejects_empty_and_blank_text(tmp_path):
    c = _client(tmp_path, FakeTTS())
    assert c.post("/tts", json={"text": ""}).status_code == 422
    assert c.post("/tts", json={"text": "   "}).status_code == 422


def test_tts_is_503_when_the_voice_is_missing(tmp_path):
    r = _client(tmp_path, MissingVoice()).post("/tts", json={"text": "hello"})
    assert r.status_code == 503


def test_language_codes_fall_back_to_english():
    assert tts.normalise_language("ar") == "ar"
    assert tts.normalise_language("AR-JO") == "ar"
    assert tts.normalise_language("en_US") == "en"
    assert tts.normalise_language("fr") == "en"
    assert tts.normalise_language(None) == "en"


def test_piper_reports_a_missing_voice_file(tmp_path):
    with pytest.raises(tts.TTSUnavailable):
        tts.PiperTTS(tmp_path).synthesize("hello", "en")
    assert tts.PiperTTS(tmp_path).warmup() == []
