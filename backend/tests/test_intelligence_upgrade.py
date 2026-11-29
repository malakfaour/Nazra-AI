import io
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import camera_modes, main, memory_intents, pipeline, routing, stt
from app.schemas import AskResponse
from app.search import Frame


def image() -> bytes:
    output = io.BytesIO()
    Image.new("RGB", (48, 48), "blue").save(output, "PNG")
    return output.getvalue()


@pytest.mark.parametrize("text", [
    "Where did I last see my bag?", "When did I last see my phone?",
    "Did I see my keys today?", "وين آخر مرة شفت شنطتي؟",
    "إيمتى آخر مرة شفت تلفوني؟", "شفت مفاتيحي اليوم؟",
])
def test_last_seen_detection(text):
    assert routing.is_last_seen(text)


def test_semantic_memory_is_not_forced_into_last_seen():
    assert not routing.is_last_seen("Where did I see the chair?")
    assert not routing.is_last_seen("What was written on the door I passed?")
    assert routing.is_recent_objects("What objects did I see recently?")
    assert routing.is_recent_objects("شو الأشياء اللي شفتها مؤخراً؟")
    assert routing.is_object_location("Where is my laptop?")
    assert routing.is_object_location("وين تلفوني؟")


@pytest.mark.asyncio
async def test_last_seen_uses_newest_verified_match(monkeypatch):
    now = datetime.now(timezone.utc)
    frames = [Frame(id=i, timestamp=(now - timedelta(minutes=minutes)).isoformat(),
                    score=0.8, image_url=f"/{i}") for i, minutes in [(1, 10), (2, 2), (3, 5)]]
    checked = []

    async def fake_search(*args, **kwargs):
        return frames

    async def fake_fetch(frame):
        checked.append(frame.id)
        return bytes([frame.id])

    async def fake_vlm(prompt, images):
        return "NOT_FOUND" if images[0] == b"\x02" else "FOUND: a black bag beside a chair"

    monkeypatch.setattr(memory_intents, "search_frames", fake_search)
    monkeypatch.setattr(memory_intents, "fetch_image", fake_fetch)
    monkeypatch.setattr(memory_intents, "ask_vlm", fake_vlm)
    result = await memory_intents.last_seen("Where did I last see my bag?", "bag", "en")
    assert checked == [2, 3] and result.frame_ids == [3]
    assert "about 5 minutes ago" in result.answer


@pytest.mark.asyncio
async def test_new_laptop_observation_overrides_older_higher_similarity(monkeypatch):
    now = datetime.now(timezone.utc)
    old = Frame(id=1, timestamp=(now - timedelta(hours=2)).isoformat(), score=0.95, image_url="/1")
    new = Frame(id=2, timestamp=(now - timedelta(minutes=1)).isoformat(), score=0.55, image_url="/2")
    search_calls = []

    async def fake_search(text, **kwargs):
        search_calls.append((text, kwargs))
        return [old, new]  # Older frame has the stronger semantic score.

    async def fake_fetch(frame):
        return bytes([frame.id])

    async def fake_vlm(prompt, images):
        return "FOUND: your laptop on the desk" if images == [b"\x02"] else "FOUND: your laptop on the bed"

    monkeypatch.setattr(memory_intents, "search_frames", fake_search)
    monkeypatch.setattr(memory_intents, "fetch_image", fake_fetch)
    monkeypatch.setattr(memory_intents, "ask_vlm", fake_vlm)
    result = await memory_intents.last_seen("Where is my laptop?", "Where is my laptop?", "en")
    assert result.frame_ids == [2]
    assert "desk" in result.answer and "bed" not in result.answer
    assert search_calls[0][0] == "laptop"
    assert search_calls[0][1]["order"] == "relevant_recent"


@pytest.mark.asyncio
async def test_last_seen_rejects_semantic_false_positive(monkeypatch):
    frame = Frame(id=9, timestamp=datetime.now(timezone.utc).isoformat(), score=0.9, image_url="/9")

    async def fake_search(*args, **kwargs):
        return [frame]

    async def fake_fetch(frame):
        return b"image"

    async def fake_vlm(*args, **kwargs):
        return "NOT_FOUND"

    monkeypatch.setattr(memory_intents, "search_frames", fake_search)
    monkeypatch.setattr(memory_intents, "fetch_image", fake_fetch)
    monkeypatch.setattr(memory_intents, "ask_vlm", fake_vlm)
    result = await memory_intents.last_seen("وين آخر مرة شفت شنطتي؟", "bag", "ar")
    assert result.frame_ids == [] and result.confidence == 0


@pytest.mark.asyncio
async def test_last_seen_never_repeats_present_tense_claim(monkeypatch):
    frame = Frame(id=10, timestamp=(datetime.now(timezone.utc) - timedelta(minutes=3)).isoformat(),
                  score=0.9, image_url="/10")

    async def fake_search(*args, **kwargs):
        return [frame]

    async def fake_fetch(_):
        return image()

    async def fake_vlm(prompt, images):
        assert "older saved frame" in prompt
        return "FOUND: your laptop. You are using it right now"

    monkeypatch.setattr(memory_intents, "search_frames", fake_search)
    monkeypatch.setattr(memory_intents, "fetch_image", fake_fetch)
    monkeypatch.setattr(memory_intents, "ask_vlm", fake_vlm)
    result = await memory_intents.last_seen("Where did I last see my laptop?", "laptop", "en")
    assert result.frame_ids == []
    assert "right now" not in result.answer.lower()


def test_read_text_uses_captured_image_without_scene_preamble(monkeypatch):
    prompts = []

    async def fake_vlm(prompt, images):
        prompts.append(prompt)
        assert images[0]
        return "EXIT\nPlatform 2" if "Transcribe only legible" in prompt else "scene"

    monkeypatch.setattr(camera_modes, "ask_vlm", fake_vlm)
    with TestClient(main.app) as client:
        read = client.post("/capture/analyze", files={"image": ("x.png", image(), "image/png")},
                           data={"task": "read_text", "language": "en"})
        invalid = client.post("/capture/analyze", files={"image": ("x.png", image(), "image/png")},
                              data={"task": "find_object", "language": "en"})
    assert read.json()["answer"] == "EXIT\nPlatform 2"
    assert invalid.status_code == 422
    assert len(prompts) == 1


@pytest.mark.asyncio
async def test_unreadable_text_is_explicit(monkeypatch):
    async def unreadable(prompt, images):
        return "NO_TEXT"

    monkeypatch.setattr(camera_modes, "ask_vlm", unreadable)
    data = camera_modes.normalized_image(image())
    assert "clear text" in await camera_modes.describe(data, "en", task="read_text")


@pytest.mark.asyncio
async def test_read_text_removes_screen_preamble_without_changing_lines(monkeypatch):
    async def fake_vlm(prompt, images):
        return "A computer screen displays text that reads:\nWELCOME TO NAZRA-AI\nRoom B-204"

    monkeypatch.setattr(camera_modes, "ask_vlm", fake_vlm)
    data = camera_modes.normalized_image(image())
    assert await camera_modes.describe(data, "en", task="read_text") == "WELCOME TO NAZRA-AI\nRoom B-204"


@pytest.mark.asyncio
async def test_last_seen_ignores_low_score_and_future_frames(monkeypatch):
    now = datetime.now(timezone.utc)
    frames = [Frame(id=1, timestamp=(now + timedelta(minutes=2)).isoformat(), score=0.9, image_url="/1"),
              Frame(id=2, timestamp=(now - timedelta(minutes=2)).isoformat(), score=0.1, image_url="/2")]

    async def fake_search(*args, **kwargs):
        return frames

    async def unexpected_fetch(frame):
        pytest.fail("no plausible image should be fetched")

    monkeypatch.setattr(memory_intents, "search_frames", fake_search)
    monkeypatch.setattr(memory_intents, "fetch_image", unexpected_fetch)
    result = await memory_intents.last_seen("Where did I last see my bag?", "bag", "en")
    assert result.frame_ids == []


def test_short_command_transcription_never_calls_gemini(monkeypatch):
    monkeypatch.setattr(main.stt, "transcribe", lambda path, language: ("Nazra, pause", "en", 0.99))
    with TestClient(main.app) as client:
        response = client.post("/transcribe", files={"audio": ("cmd.wav", b"audio", "audio/wav")},
                               data={"language": "en"})
    assert response.status_code == 200 and response.json()["text"] == "Nazra, pause"
    with TestClient(main.app) as client:
        assert client.post("/transcribe", files={"audio": ("cmd.wav", b"", "audio/wav")}).status_code == 413


@pytest.mark.asyncio
async def test_arabic_last_seen_pipeline_translates_for_search(monkeypatch):
    question = "وين آخر مرة شفت شنطتي؟"
    monkeypatch.setattr(stt, "transcribe", lambda path, language=None: (question, "ar", 0.99))
    monkeypatch.setattr(stt, "translate_to_english", lambda path: "Where did I last see my bag?")
    seen = []

    async def fake_last_seen(original, search_text, language):
        seen.append((original, search_text, language))
        return AskResponse(transcript=original, language=language, answer="لا أعرف.", frame_ids=[], confidence=0)

    monkeypatch.setattr(memory_intents, "last_seen", fake_last_seen)
    result = await pipeline.run("fake.wav", "ar")
    assert seen == [(question, "Where did I last see my bag?", "ar")]
    assert result.language == "ar"


@pytest.mark.asyncio
async def test_recent_objects_uses_only_recent_real_frames(monkeypatch):
    now = datetime.now(timezone.utc)
    good = Frame(id=3, timestamp=(now - timedelta(minutes=2)).isoformat(), score=1, image_url="/3")
    stale = Frame(id=9, timestamp=(now - timedelta(hours=2)).isoformat(), score=1, image_url="/9")
    fetched = []

    async def fake_search(text, k=3, **kwargs):
        assert kwargs["order"] == "recent" and k == 3
        return [stale, good]

    async def fake_fetch(frame):
        fetched.append(frame.id)
        return b"real image"

    async def fake_vlm(prompt, images):
        assert images == [b"real image"]
        return "A bag and a chair."

    monkeypatch.setattr(memory_intents, "search_frames", fake_search)
    monkeypatch.setattr(memory_intents, "fetch_image", fake_fetch)
    monkeypatch.setattr(memory_intents, "ask_vlm", fake_vlm)
    result = await memory_intents.recent_objects("What objects did I see recently?", "en")
    assert result.frame_ids == [3] and fetched == [3]
    assert result.answer == "A bag and a chair."
