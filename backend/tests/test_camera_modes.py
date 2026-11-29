import asyncio
import io
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import camera_modes, main, safety
from app.config import settings
from app.search import Frame


def picture(color: str, size=(64, 48)) -> bytes:
    output = io.BytesIO()
    Image.new("RGB", size, color).save(output, "PNG")
    return output.getvalue()


@pytest.fixture(autouse=True)
def clear_sessions(monkeypatch):
    camera_modes.live_sessions.sessions.clear()
    monkeypatch.setattr(settings, "mock", False)
    yield
    camera_modes.live_sessions.sessions.clear()


def test_capture_uses_uploaded_image_and_language(monkeypatch):
    seen = []

    async def fake_vlm(prompt, images):
        seen.append((prompt, Image.open(io.BytesIO(images[0])).getpixel((0, 0))))
        return "باب أزرق." if "Arabic" in prompt else "A blue door."

    monkeypatch.setattr(camera_modes, "ask_vlm", fake_vlm)
    with TestClient(main.app) as client:
        for lang, expected in [("en", "A blue door."), ("ar", "باب أزرق.")]:
            response = client.post("/capture/analyze", files={"image": ("photo.png", picture("blue"), "image/png")},
                                   data={"language": lang})
            assert response.status_code == 200
            assert response.json()["answer"] == expected
            assert response.json()["frame_ids"] == []
    assert len(seen) == 2 and all(pixel[2] > pixel[0] for _, pixel in seen)


def test_capture_rejects_bad_image_and_preserves_exif_orientation():
    with TestClient(main.app) as client:
        assert client.post("/capture/analyze", files={"image": ("bad.png", b"junk", "image/png")}).status_code == 400
        assert client.post("/capture/analyze", files={"image": ("empty.png", b"", "image/png")}).status_code == 413
    image = Image.new("RGB", (80, 40), "red")
    exif = Image.Exif()
    exif[274] = 6
    output = io.BytesIO()
    image.save(output, "JPEG", exif=exif)
    normalized = Image.open(io.BytesIO(camera_modes.normalized_image(output.getvalue())))
    assert normalized.size == (40, 80)


def test_capture_spoken_question_is_about_uploaded_image(monkeypatch):
    monkeypatch.setattr(main.stt, "transcribe", lambda path, language: ("What color is this?", language, 0.99))

    async def fake_vlm(prompt, images):
        assert "What color is this?" in prompt
        pixel = Image.open(io.BytesIO(images[0])).getpixel((0, 0))
        assert pixel[0] > pixel[2]
        return "It is red."

    monkeypatch.setattr(camera_modes, "ask_vlm", fake_vlm)
    with TestClient(main.app) as client:
        response = client.post("/capture/analyze", files={
            "image": ("photo.png", picture("red"), "image/png"),
            "question_audio": ("question.wav", b"recorded speech", "audio/wav"),
        }, data={"language": "en"})
    assert response.status_code == 200
    assert response.json()["transcript"] == "What color is this?"
    assert response.json()["answer"] == "It is red."


@pytest.mark.asyncio
async def test_live_initial_change_repeat_and_stale(monkeypatch):
    now = datetime.now(timezone.utc)
    frames = [
        Frame(id=1, timestamp=now.isoformat(), score=1, image_url="/1"),
        Frame(id=2, timestamp=now.isoformat(), score=1, image_url="/2"),
        Frame(id=3, timestamp=now.isoformat(), score=1, image_url="/3"),
        Frame(id=4, timestamp=(now - timedelta(minutes=3)).isoformat(), score=1, image_url="/4"),
    ]
    current = [frames[0]]
    calls = []

    async def fake_search(*args, **kwargs):
        return current[:]

    async def fake_fetch(frame):
        return picture("blue" if frame.id in (1, 2) else "red")

    async def fake_describe(data, language, question=None):
        calls.append(language)
        return "A door." if len(calls) == 1 else "A red wall."

    monkeypatch.setattr(camera_modes, "search_frames", fake_search)
    monkeypatch.setattr(camera_modes, "fetch_image", fake_fetch)
    monkeypatch.setattr(camera_modes, "describe", fake_describe)
    monkeypatch.setattr(settings, "live_interval_s", 0)
    session = camera_modes.live_sessions.start("en")
    sid = session.session_id
    camera_modes.live_sessions.get(sid).started_at = now - timedelta(seconds=1)
    assert (await camera_modes.live_sessions.next(sid)).status == "description"
    assert (await camera_modes.live_sessions.next(sid)).status == "unchanged"
    current[:] = [frames[1]]
    assert (await camera_modes.live_sessions.next(sid)).status == "unchanged"
    current[:] = [frames[2]]
    assert (await camera_modes.live_sessions.next(sid)).answer == "A red wall."
    current[:] = [frames[3]]
    assert (await camera_modes.live_sessions.next(sid)).status == "waiting"
    assert calls == ["en", "en"]


def test_live_lifecycle_http(monkeypatch):
    with TestClient(main.app) as client:
        started = client.post("/live/start", data={"language": "ar"}).json()
        sid = started["session_id"]
        assert started["language"] == "ar"
        assert client.post(f"/live/{sid}/pause").json()["status"] == "paused"
        assert client.get(f"/live/{sid}/next").json()["status"] == "paused"
        assert client.post(f"/live/{sid}/resume").json()["status"] == "resumed"
        assert client.delete(f"/live/{sid}").json()["status"] == "stopped"
        assert client.get(f"/live/{sid}/next").status_code == 404


@pytest.mark.asyncio
async def test_live_unavailable_and_duplicate_answer(monkeypatch):
    now = datetime.now(timezone.utc).isoformat()
    frames = [Frame(id=i, timestamp=now, score=1, image_url=f"/{i}") for i in (1, 2)]
    current = [frames[0]]

    async def fake_search(*args, **kwargs):
        return current[:]

    async def fake_fetch(frame):
        return picture("blue" if frame.id == 1 else "red")

    async def fake_describe(*args, **kwargs):
        return "باب."

    monkeypatch.setattr(camera_modes, "search_frames", fake_search)
    monkeypatch.setattr(camera_modes, "fetch_image", fake_fetch)
    monkeypatch.setattr(camera_modes, "describe", fake_describe)
    monkeypatch.setattr(settings, "live_interval_s", 0)
    sid = camera_modes.live_sessions.start("ar").session_id
    camera_modes.live_sessions.get(sid).started_at = datetime.fromisoformat(now) - timedelta(seconds=1)
    assert (await camera_modes.live_sessions.next(sid)).answer == "باب."
    current[:] = [frames[1]]
    assert (await camera_modes.live_sessions.next(sid)).status == "unchanged"

    async def broken_search(*args, **kwargs):
        raise camera_modes.httpx.ConnectError("offline")

    monkeypatch.setattr(camera_modes, "search_frames", broken_search)
    result = await camera_modes.live_sessions.next(sid)
    assert result.status == "unavailable" and result.answer == safety.unavailable("ar")


@pytest.mark.asyncio
async def test_live_rate_limit_prevents_extra_vision_or_gemini_calls(monkeypatch):
    calls = []

    async def fake_search(*args, **kwargs):
        calls.append("search")
        return []

    monkeypatch.setattr(camera_modes, "search_frames", fake_search)
    monkeypatch.setattr(settings, "live_interval_s", 5)
    sid = camera_modes.live_sessions.start("en").session_id
    assert (await camera_modes.live_sessions.next(sid)).status == "waiting"
    assert (await camera_modes.live_sessions.next(sid)).status == "rate_limited"
    assert calls == ["search"]


@pytest.mark.asyncio
async def test_pause_cancels_in_flight_automatic_description(monkeypatch):
    now = datetime.now(timezone.utc)
    started = asyncio.Event()
    was_cancelled = asyncio.Event()

    async def fake_search(*args, **kwargs):
        return [Frame(id=4, timestamp=now.isoformat(), score=1, image_url="/4")]

    async def fake_fetch(frame):
        return picture("blue")

    async def slow_describe(*args, **kwargs):
        started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            was_cancelled.set()
            raise

    monkeypatch.setattr(camera_modes, "search_frames", fake_search)
    monkeypatch.setattr(camera_modes, "fetch_image", fake_fetch)
    monkeypatch.setattr(camera_modes, "describe", slow_describe)
    sid = camera_modes.live_sessions.start("en").session_id
    camera_modes.live_sessions.get(sid).started_at = now - timedelta(seconds=1)
    pending = asyncio.create_task(camera_modes.live_sessions.next(sid))
    await asyncio.wait_for(started.wait(), 1)
    camera_modes.live_sessions.pause(sid)
    assert (await pending).status == "paused"
    assert was_cancelled.is_set()


def test_live_uploaded_frames_follow_camera_changes_without_vision_lag(monkeypatch):
    colors = []

    async def fake_describe(data, language, question=None, task="describe"):
        pixel = Image.open(io.BytesIO(data)).getpixel((0, 0))
        colors.append((language, pixel))
        return "A blue laptop." if pixel[2] > pixel[0] else "A red bed."

    monkeypatch.setattr(camera_modes, "describe", fake_describe)
    monkeypatch.setattr(settings, "live_interval_s", 0)
    with TestClient(main.app) as client:
        sid = client.post("/live/start", data={"language": "en"}).json()["session_id"]
        def send(color):
            return client.post(f"/live/{sid}/frame", files={"image": ("frame.png", picture(color), "image/png")})
        assert send("blue").json()["answer"] == "A blue laptop."
        assert send("blue").json()["status"] == "unchanged"
        assert send("red").json()["answer"] == "A red bed."
        assert client.post(f"/live/{sid}/pause").status_code == 200
        assert send("blue").json()["status"] == "paused"
        client.delete(f"/live/{sid}")
        assert send("blue").status_code == 404
    assert len(colors) == 2
