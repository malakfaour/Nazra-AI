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
    monkeypatch.setattr(settings, "vlm_provider", "local")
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


# --- routing: questions about NOW use the newest frames, not the score threshold ---

from app import routing


@pytest.mark.parametrize(
    "q",
    [
        "What's in front of me?",
        "What do you see right now?",
        "What am I holding?",
        "ماذا يوجد أمامي؟",
        "شو في قدامي",
        "Qu'y a-t-il devant moi ?",
        # phrasings from Nour's integration test (Nov 24) that used to go to memory search
        "What objects can you see?",
        "Hello, how are you? What object you can see?",
        "Can you see a chair?",
        "Do you see any stairs?",
        "Is there a chair here?",
        "Que vois-tu ?",
    ],
)
def test_now_questions(q):
    assert routing.is_about_now(q)


@pytest.mark.parametrize(
    "q",
    [
        "What was written on the door I just passed?",
        "What did that sign say?",
        "What does the sign say?",  # no cue: hybrid search
        "ماذا كان مكتوب على الباب الذي مررت به؟",
        "ما هو المكان",  # 'كان' inside 'المكان' must not count as past
        "Qu'est-ce qui était écrit sur la porte ?",
        "Did you see a chair?",  # past cue wins
        "Where did I see the chair?",
    ],
)
def test_not_now_questions(q):
    assert not routing.is_about_now(q)


def test_now_question_uses_newest_frames_even_with_low_score(real_mode, monkeypatch):
    monkeypatch.setattr(stt, "transcribe", lambda p, lang=None: ("what is in front of me", "en", 0.99))
    got = {}

    async def fake_search(text, k=3, start=None, **kw):
        got["start"] = start
        return [
            search.Frame(id=1, timestamp="2026-11-05T20:00:01+00:00", score=0.10, image_url="/f/1"),
            search.Frame(id=3, timestamp="2026-11-05T20:00:09+00:00", score=0.05, image_url="/f/3"),
            search.Frame(id=2, timestamp="2026-11-05T20:00:05+00:00", score=0.12, image_url="/f/2"),
        ]

    async def fake_vlm(prompt, images, **kw):
        return "A wooden door."

    monkeypatch.setattr(pipeline, "search_frames", fake_search)
    monkeypatch.setattr(vlm, "ask_vlm", fake_vlm)
    body = post_ask("en").json()
    assert got["start"] is not None  # time filter applied
    assert body["frame_ids"] == [3, 2]  # newest NOW_FRAMES frames
    assert body["answer"] == "A wooden door."
    assert body["confidence"] >= settings.search_min_score


def test_now_question_with_no_recent_frames_says_camera_is_off(real_mode, monkeypatch):
    monkeypatch.setattr(stt, "transcribe", lambda p, lang=None: ("what is in front of me", "en", 0.99))

    async def fake_search(text, k=3, **kw):
        return []

    monkeypatch.setattr(pipeline, "search_frames", fake_search)
    body = post_ask("en").json()
    assert body["answer"] == safety.no_live_view("en") and body["confidence"] == 0.0


def test_mixed_script_answer_is_retried_with_language_note(real_mode, monkeypatch):
    monkeypatch.setattr(stt, "transcribe", lambda p, lang=None: ("ماذا مكتوب على اللافتة", "ar", 0.98))
    calls = []

    async def fake_search(text, k=3, **kw):
        return [frame()]

    async def fake_vlm(prompt, images, **kw):
        calls.append(prompt)
        return "لا有任何 نص" if len(calls) == 1 else "تقول اللافتة EXIT."

    monkeypatch.setattr(pipeline, "search_frames", fake_search)
    monkeypatch.setattr(vlm, "ask_vlm", fake_vlm)
    body = post_ask("ar").json()
    assert len(calls) == 2 and "Write every word in Arabic" in calls[1]
    assert body["answer"] == "تقول اللافتة EXIT."  # EXIT is OCR text, so it may be quoted


# --- Rana's real /search contract (vision/README.md) ---


@pytest.mark.asyncio
async def test_search_client_sends_order(monkeypatch):
    monkeypatch.setattr(settings, "mock_search", False)
    seen = []

    def handler(req: httpx.Request):
        seen.append(json.loads(req.content))
        return httpx.Response(200, json={"frames": []})

    t = httpx.MockTransport(handler)
    await search.search_frames("door", k=3, transport=t)
    await search.search_frames("", k=2, start="2026-11-07T10:00:00+00:00", order="recent", transport=t)
    assert seen[0]["order"] == "score" and seen[0]["start"] is None
    assert seen[1] == {"text": "", "start": "2026-11-07T10:00:00+00:00", "end": None, "k": 2, "order": "recent"}


def test_now_question_asks_search_for_recent_frames(real_mode, monkeypatch):
    monkeypatch.setattr(stt, "transcribe", lambda p, lang=None: ("what is in front of me", "en", 0.99))
    got = {}

    async def fake_search(text, k=3, start=None, end=None, order="score"):
        got.update(k=k, start=start, order=order)
        return [search.Frame(id=9, timestamp="2026-11-07T10:00:05+00:00", score=1.0, image_url="/f/9")]

    async def fake_vlm(prompt, images, **kw):
        return "A staircase going up."

    monkeypatch.setattr(pipeline, "search_frames", fake_search)
    monkeypatch.setattr(vlm, "ask_vlm", fake_vlm)
    body = post_ask("en").json()
    assert got["order"] == "recent" and got["k"] == settings.now_frames and got["start"]
    assert body["frame_ids"] == [9] and body["answer"] == "A staircase going up."


def test_memory_question_below_tuned_threshold_is_not_sure(real_mode, monkeypatch):
    # Rana's tests: highest wrong match scored 0.42, so 0.45 must give "I'm not sure" at the 0.5 default
    monkeypatch.setattr(settings, "search_min_score", 0.5)

    async def fake_search(text, k=3, **kw):
        return [frame(score=0.45)]

    monkeypatch.setattr(pipeline, "search_frames", fake_search)
    body = post_ask("en").json()
    assert body["answer"] == safety.not_sure("en") and body["frame_ids"] == []


# --- silence and a search service that is down ---


def test_silent_recording_says_not_heard_and_does_not_search(real_mode, monkeypatch):
    monkeypatch.setattr(stt, "transcribe", lambda p, lang=None: ("", "ar", 0.4))

    async def boom(*a, **k):
        raise AssertionError("search must not be called for silence")

    monkeypatch.setattr(pipeline, "search_frames", boom)
    body = post_ask("ar").json()
    assert body["answer"] == safety.not_heard("ar") and body["frame_ids"] == []


def test_noise_only_transcript_counts_as_silence(real_mode, monkeypatch):
    monkeypatch.setattr(stt, "transcribe", lambda p, lang=None: (" ... ", "en", 0.3))
    assert post_ask().json()["answer"] == safety.not_heard("en")


def test_search_down_gives_spoken_unavailable_not_500(real_mode, monkeypatch):
    async def down(*a, **k):
        raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(pipeline, "search_frames", down)
    r = post_ask("en")
    assert r.status_code == 200
    assert r.json()["answer"] == safety.memory_unavailable("en") and r.json()["confidence"] == 0.0


def test_frame_image_download_failure_gives_spoken_unavailable(real_mode, monkeypatch):
    async def fake_search(text, k=3, **kw):
        return [frame(0.9, 7)]

    async def broken_fetch(f):
        raise httpx.ReadTimeout("timed out")

    monkeypatch.setattr(pipeline, "search_frames", fake_search)
    monkeypatch.setattr(pipeline, "fetch_image", broken_fetch)
    body = post_ask("fr").json()
    assert body["answer"] == safety.unavailable("en")  # stt fake says "en"
    assert body["frame_ids"] == [7]


# --- search text cleanup ---


@pytest.mark.parametrize(
    "said, sent",
    [
        ("Hello, how are you? Where did I see the chair?", "Where did I see the chair?"),
        ("Where is the exit? Where is the exit?", "Where is the exit?"),
        ("Where did I see a chair? Blah blah blah blah", "Where did I see a chair?"),
        ("Um. Okay. Thanks.", "Um. Okay. Thanks."),  # nothing left: keep the original
        ("Hello sign", "Hello sign"),  # a real sign reading "Hello" is not dropped
        ("مرحبا. وين شفت الكرسي؟", "وين شفت الكرسي؟"),
    ],
)
def test_search_query_drops_chatter(said, sent):
    assert routing.search_query(said) == sent


def test_memory_search_gets_the_cleaned_text(real_mode, monkeypatch):
    monkeypatch.setattr(stt, "transcribe", lambda p, lang=None: ("Hi there. Where did I see the chair?", "en", 0.99))
    got = {}

    async def fake_search(text, k=3, **kw):
        got["text"] = text
        return []

    monkeypatch.setattr(pipeline, "search_frames", fake_search)
    body = post_ask("en").json()
    assert got["text"] == "Where did I see the chair?"
    assert body["answer"] == safety.not_sure("en")  # memory question: still "not sure"


# --- text_original: the spoken question, so Arabic OCR text can match (Rana's /search, Nov 24) ---


async def test_search_client_sends_text_original_only_when_it_differs(monkeypatch):
    monkeypatch.setattr(settings, "mock_search", False)
    bodies = []

    def handler(req):
        bodies.append(json.loads(req.content))
        return httpx.Response(200, json={"frames": []})

    t = httpx.MockTransport(handler)
    await search.search_frames("where is the exit", text_original="وين المخرج؟", transport=t)
    await search.search_frames("where is the exit", text_original="where is the exit", transport=t)
    await search.search_frames("where is the exit", transport=t)
    assert bodies[0]["text_original"] == "وين المخرج؟"
    assert "text_original" not in bodies[1] and "text_original" not in bodies[2]  # unchanged contract


def test_arabic_memory_question_sends_spoken_text_too(real_mode, monkeypatch):
    monkeypatch.setattr(stt, "transcribe", lambda p, lang=None: ("مرحبا. وين شفت لافتة المخرج؟", "ar", 0.97))
    monkeypatch.setattr(stt, "translate_to_english", lambda p: "Hello. Where did I see the exit sign?")
    got = {}

    async def fake_search(text, k=3, text_original=None, **kw):
        got.update(text=text, original=text_original)
        return []

    monkeypatch.setattr(pipeline, "search_frames", fake_search)
    post_ask("ar")
    assert got["text"] == "Where did I see the exit sign?"  # English for CLIP, chatter dropped
    assert got["original"] == "وين شفت لافتة المخرج؟"  # as spoken, chatter dropped


def test_now_window_default_is_60_seconds():
    import os

    if "NOW_WINDOW_S" not in os.environ:  # .env may override it
        assert settings.now_window_s == 60


# --- Arabic questions: Gemini translates the transcript (Nov 30 phone test) ---


def test_arabic_question_uses_gemini_translation_for_search(real_mode, monkeypatch):
    monkeypatch.setattr(stt, "transcribe", lambda p, lang=None: ("ماذا كان يوجد على الأريكة الرمادية؟", "ar", 0.97))
    monkeypatch.setattr(stt, "translate_to_english", lambda p: pytest.fail("Whisper translate is only the fallback"))
    asked, got = {}, {}

    async def gemini_translate(text):
        asked["text"] = text
        return "What was on the gray sofa?"

    async def fake_search(text, k=3, **kw):
        got.update(text=text, original=kw.get("text_original"))
        return [frame(0.58, 43)]

    async def fake_vlm(prompt, images, **kw):
        return "كان على الأريكة الرمادية بطانية صفراء."

    monkeypatch.setattr(vlm, "translate_to_english", gemini_translate)
    monkeypatch.setattr(pipeline, "search_frames", fake_search)
    monkeypatch.setattr(vlm, "ask_vlm", fake_vlm)
    body = post_ask("ar").json()
    assert asked["text"] == "ماذا كان يوجد على الأريكة الرمادية؟"  # the transcript, not the audio
    assert got["text"] == "What was on the gray sofa?" and got["original"].startswith("ماذا كان")
    assert body["frame_ids"] == [43] and body["answer"].startswith("كان على الأريكة")


def test_whisper_translate_is_the_fallback_when_gemini_is_down(real_mode, monkeypatch):
    monkeypatch.setattr(stt, "transcribe", lambda p, lang=None: ("ماذا مكتوب على اللافتة", "ar", 0.98))
    got = {}

    async def fake_search(text, k=3, **kw):
        got["text"] = text
        return []

    monkeypatch.setattr(pipeline, "search_frames", fake_search)  # conftest makes Gemini unavailable
    post_ask("ar")
    assert got["text"] == "what does the sign say"  # from the stubbed Whisper translate


def test_arabic_what_did_i_see_a_while_ago_lists_recent_objects(real_mode, monkeypatch):
    monkeypatch.setattr(stt, "transcribe", lambda p, lang=None: ("ما ذرأيت منذ قليل؟", "ar", 0.9))
    called = {}

    async def fake_recent(question, language):
        called.update(question=question, language=language)
        return pipeline.AskResponse(transcript=question, language=language, answer="كرسي وطاولة", frame_ids=[1], confidence=1)

    monkeypatch.setattr(pipeline.memory_intents, "recent_objects", fake_recent)
    body = post_ask("ar").json()
    assert called == {"question": "ما ذرأيت منذ قليل؟", "language": "ar"} and body["answer"] == "كرسي وطاولة"


@pytest.mark.parametrize("q", ["ما ذرأيت منذ قليل؟", "شو شفت قبل شوي؟", "What did I see a little while ago?", "What did you see recently?"])
def test_recent_objects_phrasings(q):
    assert routing.is_recent_objects(q)


@pytest.mark.parametrize("q", ["What did I see on the couch?", "Where did I see the chair?", "What did I see?"])
def test_specific_memory_questions_are_not_recent_objects(q):
    assert not routing.is_recent_objects(q)


async def test_gemini_translation_request_is_text_only(monkeypatch):
    from app.config import settings as s

    monkeypatch.setattr(s, "vlm_provider", "gemini")
    monkeypatch.setattr(s, "gemini_api_key", "test-key")
    seen = {}

    def handler(req):
        seen["body"] = json.loads(req.content)
        return httpx.Response(200, json={"steps": [{"type": "model_output", "content": [{"type": "text", "text": "\"Where is the door?\""}]}]})

    monkeypatch.setattr(vlm, "_transport", httpx.MockTransport(handler))
    out = await vlm._gemini("وين الباب؟", [], None, vlm.TRANSLATE_SYSTEM)
    assert out == "\"Where is the door?\""
    assert seen["body"]["input"] == [{"type": "text", "text": "وين الباب؟"}]  # no images
    assert "translate" in seen["body"]["system_instruction"].lower()
