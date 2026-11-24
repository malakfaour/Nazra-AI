import json
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app import history
from app.config import settings
from app.main import app
from app.schemas import AskResponse


def answer(text="The sign says EXIT."):
    return AskResponse(transcript="what does it say", language="en", answer=text, frame_ids=[1], confidence=0.9)


def test_history_is_written_and_survives_a_restart():
    history.add(answer("one"))
    history.add(answer("two"))
    history._items.clear()  # simulate a restart
    history.load()
    assert [i.answer for i in history.recent()] == ["two", "one"]
    assert [i.id for i in history.recent()] == [2, 1]


def test_old_and_broken_lines_are_dropped_on_load():
    old = (datetime.now(timezone.utc) - timedelta(hours=settings.retention_hours + 1)).isoformat()
    item = history.add(answer("fresh")).model_dump()
    p = settings.qa_history_file
    p.write_text(
        json.dumps({**item, "id": 99, "asked_at": old, "answer": "stale"}) + "\n"
        + "not json\n" + json.dumps(item) + "\n",
        encoding="utf-8",
    )
    history.load()
    assert [i.answer for i in history.recent()] == ["fresh"]
    assert "stale" not in p.read_text(encoding="utf-8")  # rewritten without it


def test_cors_lets_a_browser_dashboard_read_history():
    r = TestClient(app).get("/qa-history", headers={"Origin": "http://localhost:5173"})
    assert r.status_code == 200
    assert r.headers.get("access-control-allow-origin") in ("*", "http://localhost:5173")


def test_startup_loads_history_without_whisper_in_mock_mode(monkeypatch):
    monkeypatch.setattr(settings, "mock", True)
    history.add(answer("kept"))
    history._items.clear()
    with TestClient(app) as c:  # runs the lifespan
        assert c.get("/qa-history").json()[0]["answer"] == "kept"


def test_real_mode_preloads_whisper_at_startup(monkeypatch):
    import threading

    from app import stt

    loaded = threading.Event()
    monkeypatch.setattr(settings, "mock", False)
    monkeypatch.setattr(settings, "whisper_preload", True)
    monkeypatch.setattr(stt, "_get_model", loaded.set)
    with TestClient(app) as c:
        assert c.get("/health").status_code == 200
        assert loaded.wait(5)
