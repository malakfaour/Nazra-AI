import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app import pipeline, safety, search, stt, vlm
from app.config import settings
from app.main import app


def frame(score=0.9, i=1):
    return search.Frame(id=i, timestamp="2026-11-05T20:00:00+00:00", score=score,
                        ocr_text="EXIT", objects=["door"], image_url=f"/frames/{i}/image")


@pytest.fixture
def real_mode(monkeypatch):
    monkeypatch.setattr(settings, "mock", False)
    monkeypatch.setattr(stt, "transcribe", lambda p, lang=None: ("what does the sign say", "en", 0.99))
    monkeypatch.setattr(stt, "translate_to_english", lambda p: "what does the sign say")

    async def fake_fetch(f):
        return b"img"

    monkeypatch.setattr(pipeline, "fetch_image", fake_fetch)


def post_ask(language="auto"):
    return TestClient(app).post(
        "/ask", files={"audio": ("q.wav", b"x", "audio/wav")}, data={"language": language}
    )


def test_low_score_gives_not_sure_without_calling_vlm(real_mode, monkeypatch):
    async def fake_search(text, k=3, **kw):
        return [frame(score=0.05)]

    async def boom(*a, **k):
        raise AssertionError("VLM must not be called")

    monkeypatch.setattr(pipeline, "search_frames", fake_search)
    monkeypatch.setattr(vlm, "ask_vlm", boom)
    body = post_ask().json()
    assert body["answer"] == safety.not_sure("en") and body["frame_ids"] == []


def test_good_frames_use_vlm_answer(real_mode, monkeypatch):
    async def fake_search(text, k=3, **kw):
        return [frame(0.9, 1), frame(0.8, 2)]

    seen = {}

    async def fake_vlm(prompt, images, **kw):
        seen["prompt"], seen["n"] = prompt, len(images)
        return "The sign says EXIT."

    monkeypatch.setattr(pipeline, "search_frames", fake_search)
    monkeypatch.setattr(vlm, "ask_vlm", fake_vlm)
    body = post_ask("en").json()
    assert body["answer"] == "The sign says EXIT."
    assert body["frame_ids"] == [1, 2] and seen["n"] == 2
    assert "EXIT" in seen["prompt"] and "Question: what does the sign say" in seen["prompt"]


def test_unsafe_answer_is_retried_then_blocked(real_mode, monkeypatch):
    async def fake_search(text, k=3, **kw):
        return [frame()]

    calls = []

    async def fake_vlm(prompt, images, **kw):
        calls.append(prompt)
        return "The path is safe."

    monkeypatch.setattr(pipeline, "search_frames", fake_search)
    monkeypatch.setattr(vlm, "ask_vlm", fake_vlm)
    body = post_ask().json()
    assert len(calls) == 2 and "forbidden word" in calls[1]
    assert body["answer"] == safety.not_sure("en") and body["confidence"] == 0.0


def test_arabic_question_searches_in_english(real_mode, monkeypatch):
    monkeypatch.setattr(stt, "transcribe", lambda p, lang=None: ("ماذا مكتوب على اللافتة", "ar", 0.98))
    got = {}

    async def fake_search(text, k=3, **kw):
        got["text"] = text
        return []

    monkeypatch.setattr(pipeline, "search_frames", fake_search)
    body = post_ask("ar").json()
    assert got["text"] == "what does the sign say"  # translated for CLIP
    assert body["language"] == "ar" and body["answer"] == safety.not_sure("ar")


async def test_ask_vlm_strips_think_and_uses_generate(monkeypatch):
    seen = {}

    def fake_generate(prompt, images, model_id, system):
        seen.update(prompt=prompt, n=len(images), model=model_id, system=system)
        return "<think>hmm</think>A red door."

    monkeypatch.setattr(vlm, "_generate", fake_generate)
    out = await vlm.ask_vlm("q", [b"a", b"b"], model="m")
    assert out == "A red door."
    assert seen["n"] == 2 and seen["model"] == "m" and "ONLY what is visible" in seen["system"]


def test_prep_downscales_large_images():
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (3000, 2000), "red").save(buf, format="PNG")
    img = vlm._prep(buf.getvalue())
    assert max(img.size) <= settings.vlm_max_side and img.mode == "RGB"


@pytest.mark.asyncio
async def test_search_client_parses_contract(monkeypatch):
    monkeypatch.setattr(settings, "mock_search", False)

    def handler(req: httpx.Request):
        assert req.url.path == "/search" and json.loads(req.content)["k"] == 2
        return httpx.Response(200, json={"frames": [
            {"id": 7, "timestamp": "t", "score": 0.7, "ocr_text": "DOOR", "objects": ["door"], "image_url": "/frames/7/image"}
        ]})

    frames = await search.search_frames("door", k=2, transport=httpx.MockTransport(handler))
    assert frames[0].id == 7 and frames[0].objects == ["door"]
