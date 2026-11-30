"""GET /frames/{id}/image and GET /memory/summary (the app's memory card and answer thumbnails)."""
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from app import history, memory_view
from app.config import settings
from app.main import app
from app.schemas import AskResponse

NOW = datetime(2026, 11, 30, 16, 0, tzinfo=timezone.utc)


def iso(minutes_ago: float) -> str:
    return (NOW - timedelta(minutes=minutes_ago)).isoformat()


FRAMES = [
    {"id": 7, "timestamp": iso(2), "objects": ["chair", "table"]},
    {"id": 6, "timestamp": iso(10), "objects": ["chair"]},
    {"id": 5, "timestamp": iso(50), "objects": ["door"]},  # older than 30 min: not in recent objects
]


def vision(handler_frames=FRAMES, image_status=200):
    def handler(req: httpx.Request):
        if req.url.path == "/frames":
            assert "start" in req.url.params
            return httpx.Response(200, json={"frames": handler_frames})
        if req.url.path.startswith("/frames/") and req.url.path.endswith("/image"):
            if image_status != 200:
                return httpx.Response(image_status, json={"detail": "x"})
            return httpx.Response(200, content=b"\xff\xd8thumb" if req.url.params.get("thumb") else b"\xff\xd8full",
                                  headers={"content-type": "image/jpeg"})
        return httpx.Response(404)
    return httpx.MockTransport(handler)


@pytest.fixture(autouse=True)
def real_search(monkeypatch):
    monkeypatch.setattr(settings, "mock_search", False)


async def test_summary_counts_frames_latest_and_recent_objects():
    s = await memory_view.summary(now=NOW, transport=vision())
    assert s.vision_online and s.frames_recent == 3
    assert s.latest_frame_id == 7 and s.latest_frame_at.startswith("2026-11-30T15:58")
    assert s.recent_objects == ["chair", "table"]  # door is older than 30 minutes


async def test_summary_counts_questions_in_the_last_day():
    history.add(AskResponse(transcript="q", language="en", answer="a", frame_ids=[], confidence=0.9))
    s = await memory_view.summary(now=datetime.now(timezone.utc), transport=vision([]))
    assert s.questions_today == 1 and s.frames_recent == 0 and s.latest_frame_id is None


async def test_summary_when_vision_is_down():
    def down(req):
        raise httpx.ConnectError("refused")
    s = await memory_view.summary(now=NOW, transport=httpx.MockTransport(down))
    assert s.vision_online is False and s.frames_recent == 0


async def test_frame_image_full_and_thumb():
    assert await memory_view.frame_image(7, transport=vision()) == b"\xff\xd8full"
    assert await memory_view.frame_image(7, thumb=True, transport=vision()) == b"\xff\xd8thumb"


async def test_frame_image_missing_and_unreachable():
    with pytest.raises(memory_view.FrameUnavailable) as e:
        await memory_view.frame_image(99, transport=vision(image_status=404))
    assert e.value.status == 404

    def down(req):
        raise httpx.ConnectError("refused")
    with pytest.raises(memory_view.FrameUnavailable) as e:
        await memory_view.frame_image(1, transport=httpx.MockTransport(down))
    assert e.value.status == 503


def test_endpoints(monkeypatch):
    async def fake_image(frame_id, thumb=False):
        if frame_id == 404:
            raise memory_view.FrameUnavailable(404, "gone")
        return b"\xff\xd8jpeg"

    async def fake_summary():
        return memory_view.MemorySummary(vision_online=True, frames_recent=3, latest_frame_id=7,
                                         latest_frame_at=iso(2), recent_objects=["chair"], questions_today=2)

    monkeypatch.setattr(memory_view, "frame_image", fake_image)
    monkeypatch.setattr(memory_view, "summary", fake_summary)
    c = TestClient(app)
    r = c.get("/frames/7/image?thumb=true")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and r.content == b"\xff\xd8jpeg"
    assert c.get("/frames/404/image").status_code == 404
    body = c.get("/memory/summary").json()
    assert body["frames_recent"] == 3 and body["recent_objects"] == ["chair"] and body["questions_today"] == 2
