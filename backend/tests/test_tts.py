"""POST /tts forwards to the vision service's Piper endpoint. No network: httpx.MockTransport."""
import httpx
import pytest
from fastapi.testclient import TestClient

from app import tts
from app.main import app

WAV = b"RIFF....WAVEfmt "


def vision(status=200, seen=None):
    def handler(req: httpx.Request):
        if seen is not None:
            seen.append((req.url.path, req.content))
        return httpx.Response(status, content=WAV if status == 200 else b'{"detail":"x"}',
                              headers={"content-type": "audio/wav"})
    return httpx.MockTransport(handler)


async def test_synthesize_posts_text_and_language():
    seen = []
    assert await tts.synthesize("hello", "en", transport=vision(seen=seen)) == WAV
    assert seen[0][0] == "/tts" and b'"language":"en"' in seen[0][1].replace(b" ", b"")


@pytest.mark.parametrize("vision_status,expected", [(503, 503), (422, 422), (500, 502), (404, 502)])
async def test_synthesize_maps_vision_errors(vision_status, expected):
    with pytest.raises(tts.TTSUnavailable) as e:
        await tts.synthesize("hello", "en", transport=vision(vision_status))
    assert e.value.status == expected


async def test_synthesize_when_vision_is_down():
    def down(req):
        raise httpx.ConnectError("refused")
    with pytest.raises(tts.TTSUnavailable) as e:
        await tts.synthesize("hello", "en", transport=httpx.MockTransport(down))
    assert e.value.status == 503


def test_endpoint_returns_wav(monkeypatch):
    async def fake(text, language, transport=None):
        assert (text, language) == ("مرحبا", "ar")
        return WAV
    monkeypatch.setattr(tts, "synthesize", fake)
    r = TestClient(app).post("/tts", json={"text": "مرحبا", "language": "ar"})
    assert r.status_code == 200 and r.headers["content-type"] == "audio/wav" and r.content == WAV


def test_endpoint_validates_and_reports_unavailable(monkeypatch):
    c = TestClient(app)
    assert c.post("/tts", json={"text": ""}).status_code == 422
    assert c.post("/tts", json={"text": "   "}).status_code == 422
    assert c.post("/tts", json={"text": "hi", "language": "fr"}).status_code == 422

    async def down(text, language, transport=None):
        raise tts.TTSUnavailable(503, "speech service is not reachable")
    monkeypatch.setattr(tts, "synthesize", down)
    assert c.post("/tts", json={"text": "hi"}).status_code == 503
