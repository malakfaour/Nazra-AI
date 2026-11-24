"""Gemini provider: request shape, response parsing, errors. No network: httpx.MockTransport."""
import io
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import pipeline, safety, search, stt, vlm
from app.config import settings
from app.main import app


def jpeg() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (2000, 1000), "blue").save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture
def gemini(monkeypatch):
    monkeypatch.setattr(settings, "vlm_provider", "gemini")
    monkeypatch.setattr(settings, "gemini_api_key", "test-key")
    calls = []

    def use(handler):
        def wrapped(req: httpx.Request):
            calls.append(req)
            return handler(req)

        monkeypatch.setattr(vlm, "_transport", httpx.MockTransport(wrapped))
        return calls

    return use


def ok(text):
    return lambda req: httpx.Response(200, json={
        "id": "i1",
        "steps": [
            {"type": "thought", "content": [{"type": "thought", "text": "hmm"}]},
            {"type": "model_output", "content": [{"type": "text", "text": text}]},
        ],
    })


async def test_request_shape(gemini):
    calls = gemini(ok("A blue wall."))
    out = await vlm.ask_vlm("Question: what is this?", [jpeg(), jpeg()])
    assert out == "A blue wall."
    req = calls[0]
    assert req.headers["x-goog-api-key"] == "test-key" and "Api-Revision" in req.headers
    body = json.loads(req.content)
    assert body["model"] == settings.gemini_model
    assert "ONLY what is visible" in body["system_instruction"]
    assert body["input"][0] == {"type": "text", "text": "Question: what is this?"}  # text first
    imgs = body["input"][1:]
    assert len(imgs) == 2 and all(i["type"] == "image" and i["mime_type"] == "image/jpeg" for i in imgs)
    # downscaled before upload
    import base64
    sent = Image.open(io.BytesIO(base64.b64decode(imgs[0]["data"])))
    assert max(sent.size) <= settings.vlm_max_side


def test_parses_output_text_and_skips_thoughts():
    assert vlm._interaction_text({"output_text": "Hi"}) == "Hi"
    assert vlm._interaction_text({"steps": [
        {"content": [{"type": "text", "text": "A "}, {"type": "text", "text": "door."}]},
    ]}) == "A door."
    assert vlm._interaction_text({"steps": [{"content": [{"type": "thought", "text": "x"}]}]}) == ""


async def test_retries_once_on_rate_limit(gemini, monkeypatch):
    async def no_sleep(_):
        return None

    monkeypatch.setattr(vlm.asyncio, "sleep", no_sleep)
    replies = iter([httpx.Response(429, text="slow down"), ok("A chair.")(None)])
    calls = gemini(lambda req: next(replies))
    assert await vlm.ask_vlm("q", [jpeg()]) == "A chair." and len(calls) == 2


@pytest.mark.parametrize("status", [400, 403])
async def test_http_error_raises_unavailable(gemini, status):
    gemini(lambda req: httpx.Response(status, text="bad key"))
    with pytest.raises(vlm.VLMUnavailable):
        await vlm.ask_vlm("q", [jpeg()])


async def test_missing_key_raises_unavailable(monkeypatch):
    monkeypatch.setattr(settings, "vlm_provider", "gemini")
    monkeypatch.setattr(settings, "gemini_api_key", "")
    with pytest.raises(vlm.VLMUnavailable, match="GEMINI_API_KEY"):
        await vlm.ask_vlm("q", [jpeg()])


def test_pipeline_says_unavailable_when_vlm_down(monkeypatch):
    monkeypatch.setattr(settings, "mock", False)
    monkeypatch.setattr(settings, "vlm_provider", "gemini")
    monkeypatch.setattr(settings, "gemini_api_key", "")
    monkeypatch.setattr(stt, "transcribe", lambda p, lang=None: ("ماذا مكتوب على اللافتة", "ar", 0.98))
    monkeypatch.setattr(stt, "translate_to_english", lambda p: "what does the sign say")

    async def fake_search(text, k=3, **kw):
        return [search.Frame(id=5, timestamp="2026-11-05T20:00:00+00:00", score=0.9, image_url="/f/5")]

    async def fake_fetch(f):
        return jpeg()

    monkeypatch.setattr(pipeline, "search_frames", fake_search)
    monkeypatch.setattr(pipeline, "fetch_image", fake_fetch)
    body = TestClient(app).post(
        "/ask", files={"audio": ("q.wav", b"x", "audio/wav")}, data={"language": "ar"}
    ).json()
    assert body["answer"] == safety.unavailable("ar") and body["confidence"] == 0.0


@pytest.mark.parametrize("lang", ["en", "ar", "fr"])
def test_unavailable_phrase_passes_own_filter(lang):
    assert safety.problem(safety.unavailable(lang), lang) is None


# --- network hiccups (Nov 24: "Where did I see the chair?" failed right after a reboot) ---


async def test_network_hiccup_is_retried_once(gemini, monkeypatch):
    monkeypatch.setattr(vlm.asyncio, "sleep", lambda s: _noop())
    tries = []

    def flaky(req):
        tries.append(1)
        if len(tries) == 1:
            raise httpx.ConnectError("Network is unreachable")
        return ok("A chair.")(req)

    gemini(flaky)
    assert await vlm.ask_vlm("q", [jpeg()]) == "A chair."
    assert len(tries) == 2


async def test_repeated_timeout_names_the_error(gemini, monkeypatch):
    monkeypatch.setattr(vlm.asyncio, "sleep", lambda s: _noop())

    def timeout(req):
        raise httpx.ReadTimeout("")  # str() is empty: the old message said nothing

    gemini(timeout)
    with pytest.raises(vlm.VLMUnavailable, match="ReadTimeout"):
        await vlm.ask_vlm("q", [jpeg()])


async def _noop():
    return None
