from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import pipeline, routing, safety, search, stt, vlm
from app.config import settings
from app.main import app


@pytest.mark.parametrize("question, seconds", [
    ("What was in front of me one minute ago?", 60),
    ("What was in front of me before one minute?", 60),
    ("What did I see five minutes ago?", 300),
    ("three minutes earlier", 180),
    ("12 minutes ago", 720),
    ("two hours ago", 7200),
    ("30 seconds ago", 30),
    ("شو كان قدامي قبل دقيقة؟", 60),
    ("شو كان قدامي قبل دقيقتين؟", 120),
    ("شو شفت قبل خمس دقايق؟", 300),
    ("منذ دقيقة", 60),
    ("منذ خمس دقائق", 300),
    ("قبل ثلاثة دقائق", 180),
    ("قبل تلات دقايق", 180),
    ("قبل ٣ دقائق", 180),
    ("قبل ساعتين", 7200),
    ("منذ ١٥ ثانية", 15),
])
def test_explicit_historical_time(question, seconds):
    assert routing.historical_seconds(question) == seconds


@pytest.mark.parametrize("question", [
    "What is in front of me now?", "What was written on the door I passed earlier?",
    "Where did I see the chair?", "I waited five minutes", "five minutes",
    "before the door", "شو في قدامي هلق؟", "قبل شوي", "قبل الباب",
    "منذ مدة", "قبل دقائق", "منذ ساعات", "zero minutes ago", "0 minutes ago", "????",
])
def test_no_explicit_time(question):
    assert routing.historical_seconds(question) is None


def test_lebanon_calendar_boundaries_are_converted_to_utc():
    winter = datetime(2026, 11, 29, 12, tzinfo=timezone.utc)
    summer = datetime(2026, 7, 29, 12, tzinfo=timezone.utc)
    assert routing.broad_history_range("What did you see yesterday?", winter) == (
        datetime(2026, 11, 27, 22, tzinfo=timezone.utc),
        datetime(2026, 11, 28, 22, tzinfo=timezone.utc))
    assert routing.broad_history_range("شو شفت مبارح؟", summer) == (
        datetime(2026, 7, 27, 21, tzinfo=timezone.utc),
        datetime(2026, 7, 28, 21, tzinfo=timezone.utc))


@pytest.mark.asyncio
async def test_earlier_today_uses_calendar_window_not_latest_frame(monkeypatch):
    monkeypatch.setattr(pipeline, "datetime", FixedDatetime)
    seen = []
    older = search.Frame(id=1, timestamp=(NOW - timedelta(hours=2)).isoformat(), score=1)
    latest = search.Frame(id=2, timestamp=(NOW - timedelta(minutes=2)).isoformat(), score=1)

    async def fake_search(text, **kwargs):
        seen.append(kwargs)
        return [latest, older]

    monkeypatch.setattr(pipeline, "search_frames", fake_search)
    frames, _, _ = await pipeline._find_frames("What did you see earlier today?", "")
    assert [f.id for f in frames] == [1]
    assert seen[0]["order"] == "recent"


NOW = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)


class FixedDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW


def frame(frame_id, offset, score=1.0):
    return search.Frame(id=frame_id, timestamp=(NOW - timedelta(seconds=60 - offset)).isoformat(),
                        score=score, image_url=f"/frames/{frame_id}/image")


@pytest.mark.asyncio
async def test_time_window_selects_nearest_frames(monkeypatch):
    monkeypatch.setattr(pipeline, "datetime", FixedDatetime)
    monkeypatch.setattr(settings, "max_frames", 3)
    calls = []

    async def fake_search(text, k=3, start=None, end=None, order="score"):
        calls.append((text, k, start, end, order))
        if end == (NOW - timedelta(seconds=60)).isoformat():
            return [frame(1, -2, 0.01), frame(2, -25), frame(9, -60)]
        return [frame(3, 25), frame(4, 3), frame(5, 8)]

    monkeypatch.setattr(pipeline, "search_frames", fake_search)
    frames, confidence, about_now = await pipeline._find_frames(
        "What was in front of me one minute ago?", "What was in front of me one minute ago?"
    )
    target = NOW - timedelta(seconds=60)
    assert calls == [
        ("", 3, (target - timedelta(seconds=45)).isoformat(), target.isoformat(), "recent"),
        ("", 20, target.isoformat(), (target + timedelta(seconds=45)).isoformat(), "recent"),
    ]
    assert [f.id for f in frames] == [1, 4, 5]
    assert confidence >= settings.search_min_score and not about_now


@pytest.mark.parametrize("question, lang, expected", [
    ("What was in front of me one minute ago?", "en", "A door was there."),
    ("شو كان قدامي قبل دقيقة؟", "ar", "كان هناك باب."),
])
def test_historical_answer_uses_actual_images_and_original_language(
    monkeypatch, question, lang, expected
):
    monkeypatch.setattr(settings, "mock", False)
    monkeypatch.setattr(pipeline, "datetime", FixedDatetime)
    monkeypatch.setattr(stt, "transcribe", lambda path, hint=None: (question, lang, 0.99))
    monkeypatch.setattr(stt, "translate_to_english", lambda path: pytest.fail("no translation needed"))
    calls = []

    async def fake_search(text, k=3, start=None, end=None, order="score"):
        calls.append((text, order))
        return [frame(7, -1)] if end == (NOW - timedelta(seconds=60)).isoformat() else []

    async def fake_fetch(f):
        assert f.id == 7
        return b"image bytes"

    async def fake_vlm(prompt, images):
        assert question in prompt and images == [b"image bytes"]
        assert f"Answer in {'Arabic' if lang == 'ar' else 'English'}" in prompt
        return expected

    monkeypatch.setattr(pipeline, "search_frames", fake_search)
    monkeypatch.setattr(pipeline, "fetch_image", fake_fetch)
    monkeypatch.setattr(vlm, "ask_vlm", fake_vlm)
    body = TestClient(app).post("/ask", files={"audio": ("q.wav", b"x", "audio/wav")},
                                data={"language": lang}).json()
    assert body["language"] == lang and body["answer"] == expected
    assert body["frame_ids"] == [7] and calls == [("", "recent"), ("", "recent")]


@pytest.mark.parametrize("question, lang", [
    ("What did I see five minutes ago?", "en"),
    ("شو شفت قبل خمس دقايق؟", "ar"),
])
def test_no_frames_near_requested_time(monkeypatch, question, lang):
    monkeypatch.setattr(settings, "mock", False)
    monkeypatch.setattr(stt, "transcribe", lambda path, hint=None: (question, lang, 0.99))
    monkeypatch.setattr(stt, "translate_to_english", lambda path: pytest.fail("no translation needed"))

    async def fake_search(*args, **kwargs):
        return []

    async def fake_vlm(*args, **kwargs):
        pytest.fail("no images means no Gemini request")

    monkeypatch.setattr(pipeline, "search_frames", fake_search)
    monkeypatch.setattr(vlm, "ask_vlm", fake_vlm)
    body = TestClient(app).post("/ask", files={"audio": ("q.wav", b"x", "audio/wav")},
                                data={"language": lang}).json()
    assert body["answer"] == safety.no_saved_observation(lang) and body["frame_ids"] == []


@pytest.mark.asyncio
async def test_semantic_memory_remains_score_based(monkeypatch):
    calls = []

    async def fake_search(text, k=3, **kwargs):
        calls.append((text, kwargs))
        return [frame(8, -100, 0.9)]

    monkeypatch.setattr(pipeline, "search_frames", fake_search)
    frames, _, about_now = await pipeline._find_frames(
        "What was written on the sign I passed earlier?", "What was written on the sign I passed earlier?"
    )
    assert [f.id for f in frames] == [8] and not about_now
    assert calls[0][1].get("order", "score") == "score"
    assert calls[0][1]["text_original"].startswith("What was written")
