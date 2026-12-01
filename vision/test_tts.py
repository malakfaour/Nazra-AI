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


def test_split_keeps_every_word_and_respects_the_limit():
    ar = "\u0631\u0623\u064a\u062a \u0627\u0644\u0643\u0631\u0633\u064a"
    text = " ".join([ar] * 60)  # one very long sentence, no punctuation at all
    chunks = tts.split_text(text, max_len=100)
    assert all(len(c) <= 100 for c in chunks) and len(chunks) > 1
    assert " ".join(chunks).split() == text.split()


def test_split_uses_arabic_question_mark_and_comma():
    a, b, c = "\u0645\u0627 \u0647\u0648", "\u0647\u0630\u0627", "\u0646\u0639\u0645"
    assert tts.split_text(f"{a}\u061f {b}\u060c {c}.", max_len=8) == [f"{a}\u061f", f"{b}\u060c", f"{c}."]
    assert tts.split_text("One. Two! Three?") == ["One. Two! Three?"]  # short sentences are packed together
    assert tts.split_text("   ") == []


def test_split_handles_a_single_word_longer_than_the_limit():
    chunks = tts.split_text("x" * 250, max_len=100)
    assert "".join(chunks) == "x" * 250 and all(len(c) <= 100 for c in chunks)


def test_wav_bytes_is_a_valid_mono_16_bit_wav():
    import numpy as np

    data = tts.wav_bytes(np.array([0.0, 0.5, -0.5, 2.0], dtype=np.float32), 24000)
    with wave.open(io.BytesIO(data)) as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()) == (1, 2, 24000, 4)


def test_supertonic_reports_missing_files(tmp_path):
    engine = tts.SupertonicTTS(tmp_path)
    assert engine.warmup() == []
    with pytest.raises(tts.TTSUnavailable):
        engine.synthesize("hello", "en")


def test_supertonic_speaks_every_chunk_in_order(tmp_path):
    import numpy as np

    class FakeEngine:
        sample_rate = 1000

        def __init__(self):
            self.heard = []

        def __call__(self, text, lang, style, steps, speed):
            self.heard.append((text, lang))
            return np.ones((1, 1500), np.float32) * 0.1, np.array([1.0])  # 1.0 s of audio, 1500 samples

    engine = tts.SupertonicTTS(tmp_path)
    engine._engine, engine._style = FakeEngine(), object()
    text = ". ".join(["word " * 30] * 3)  # three sentences of about 150 characters: three chunks
    data = engine.synthesize(text, "ar")
    assert [h[1] for h in engine._engine.heard] == ["ar"] * 3
    with wave.open(io.BytesIO(data)) as w:
        # 3 x 1.0 s of speech (trimmed to the reported duration) + 2 pauses of 0.25 s
        assert w.getnframes() == 3 * 1000 + 2 * int(tts.PAUSE_S * 1000)
