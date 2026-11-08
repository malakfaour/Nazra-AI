import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def _mock_mode(monkeypatch):
    """These tests send fake audio, so they always use the mock answer, even when .env has MOCK=0."""
    monkeypatch.setattr(settings, "mock", True)


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_ask_english_and_history():
    r = client.post("/ask", files={"audio": ("q.wav", b"fake", "audio/wav")}, data={"language": "en"})
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"transcript", "language", "answer", "frame_ids", "confidence"}
    assert body["language"] == "en"
    assert "sure" in body["answer"].lower()
    h = client.get("/qa-history").json()
    assert h and h[0]["transcript"] == body["transcript"]


def test_ask_arabic_and_auto():
    r = client.post("/ask", files={"audio": ("q.wav", b"x", "audio/wav")}, data={"language": "ar"})
    assert r.json()["language"] == "ar"
    r = client.post("/ask", files={"audio": ("q.wav", b"x", "audio/wav")})
    assert r.json()["language"] == "en"


def test_ask_rejects_bad_language():
    r = client.post("/ask", files={"audio": ("q.wav", b"x", "audio/wav")}, data={"language": "xx"})
    assert r.status_code == 422


def test_events_websocket_receives_status():
    with client.websocket_connect("/events") as ws:
        assert ws.receive_json()["stage"] == "idle"
        client.post("/ask", files={"audio": ("q.wav", b"x", "audio/wav")})
        stages = [ws.receive_json()["stage"] for _ in range(5)]
        assert stages == ["transcribing", "searching", "answering", "done", "idle"]
