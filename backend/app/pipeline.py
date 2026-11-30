"""The real /ask pipeline: audio -> Whisper -> search -> VLM -> safety filter -> answer."""
import asyncio
import logging
import time
from datetime import datetime, timedelta, timezone

import httpx

from . import memory_intents, routing, safety, stt, vlm
from .config import settings
from .events import hub
from .schemas import AskResponse
from .search import Frame, fetch_image, search_frames
from .vlm import VLMUnavailable

log = logging.getLogger("uvicorn.error")  # shown in the uvicorn terminal

RETRY_NOTE = {
    "banned": (
        "\n\nIMPORTANT: your previous answer used a forbidden word. Do not use the words safe, "
        "clear, danger-free or similar. Only state what is visible."
    ),
    "script": (
        "\n\nIMPORTANT: your previous answer mixed in words from another language or script. "
        "Write every word in {lang}. Only copy foreign words when quoting text read from the frames."
    ),
    "empty": "\n\nIMPORTANT: your previous answer was empty. Answer in one short sentence.",
}


def _newest_first(frames: list[Frame]) -> list[Frame]:
    def key(f: Frame) -> datetime:
        try:
            return datetime.fromisoformat(f.timestamp.replace("Z", "+00:00"))
        except ValueError:
            return datetime.min.replace(tzinfo=timezone.utc)

    return sorted(frames, key=key, reverse=True)


def _timestamp(frame: Frame) -> datetime | None:
    try:
        value = datetime.fromisoformat(frame.timestamp.replace("Z", "+00:00"))
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    except (AttributeError, ValueError):
        return None


async def _find_frames(question: str, search_text: str) -> tuple[list[Frame], float, bool]:
    """Return (frames, confidence, about_now). Empty frames means "I'm not sure".

    question = as spoken (any language), search_text = cleaned English text for CLIP.
    """
    past_seconds = routing.historical_seconds(question)
    if past_seconds is not None:
        target = datetime.now(timezone.utc) - timedelta(seconds=past_seconds)
        tolerance = timedelta(seconds=max(45, min(120, round(past_seconds * 0.05))))
        start = target - tolerance
        end = target + tolerance
        # The API sorts by newest timestamp. Search on both sides of the target so
        # newer frames cannot crowd out those captured just before it.
        before, after = await asyncio.gather(
            search_frames("", k=settings.max_frames, start=start.isoformat(),
                          end=target.isoformat(), order="recent"),
            search_frames("", k=20, start=target.isoformat(),
                          end=end.isoformat(), order="recent"),
        )
        by_id = {f.id: f for f in before + after}
        near = [f for f in by_id.values() if (stamp := _timestamp(f)) is not None
                and start <= stamp <= end]
        frames = sorted(near, key=lambda f: (abs((_timestamp(f) - target).total_seconds()),
                                              -_timestamp(f).timestamp()))[:settings.max_frames]
        top = max((f.score for f in frames), default=0.0)
        log.info("NAZRA_MEMORY_SEARCH kind=relative seconds=%d window_s=%d count=%d",
                 past_seconds, round(tolerance.total_seconds()), len(frames))
        return frames, (max(top, settings.search_min_score) if frames else 0.0), False

    day_range = routing.broad_history_range(question, datetime.now(timezone.utc))
    if day_range is not None:
        start, end = day_range
        found = await search_frames("", k=20, start=start.isoformat(), end=end.isoformat(), order="recent")
        frames = [f for f in found if (stamp := _timestamp(f)) is not None and start <= stamp < end]
        frames = frames[:settings.max_frames]
        log.info("NAZRA_MEMORY_SEARCH kind=calendar count=%d", len(frames))
        return frames, (1.0 if frames else 0.0), False

    if routing.is_about_now(question, search_text):
        start = (datetime.now(timezone.utc) - timedelta(seconds=settings.now_window_s)).isoformat(
            timespec="seconds"
        )
        # order="recent": Rana's /search returns the newest frames in the window (score 1.0).
        # No frame in the window means the camera stopped or nothing new was kept -> not sure.
        found = await search_frames(search_text, k=settings.now_frames, start=start, order="recent")
        frames = _newest_first(found)[: settings.now_frames]
        # The answer comes from what the camera sees now, not from a meaning match, so the
        # score threshold does not apply; report at least the threshold so the app does not
        # show its "not sure" screen for a real answer.
        top = max((f.score for f in frames), default=0.0)
        return frames, (max(top, settings.search_min_score) if frames else 0.0), True

    # the spoken question too, so an Arabic question can match Arabic OCR text (English can't)
    frames = await search_frames(search_text, k=settings.max_frames, text_original=routing.search_query(question))
    top = max((f.score for f in frames), default=0.0)
    if top < settings.search_min_score:
        return [], top, False
    return frames, top, False


async def _english(text: str, audio_path: str) -> str:
    """English version of a non-English question: Gemini translates the transcript (accurate,
    ~1 s); Whisper's translate pass on the audio is the fallback when Gemini is unreachable."""
    try:
        english = await vlm.translate_to_english(text)
        log.info("NAZRA_TRANSLATE source=gemini chars=%d", len(english))
        return english
    except VLMUnavailable as e:
        log.warning("Gemini translation unavailable (%s); using Whisper translate", str(e)[:120])
        return await asyncio.to_thread(stt.translate_to_english, audio_path)


def _has_words(text: str) -> bool:
    return any(ch.isalpha() for ch in text)


async def _cannot_answer(text: str, lang: str, reason: str, frame_ids: list[int] | None = None) -> AskResponse:
    """A spoken 'sorry, not now' instead of an HTTP 500 the user would never hear."""
    log.warning("Cannot answer %r: %s", text, reason)  # shows in the uvicorn terminal
    await hub.publish("status", "error", reason=reason[:200])
    return AskResponse(
        transcript=text, language=lang,
        answer=safety.memory_unavailable(lang) if "search unavailable" in reason or "memory unavailable" in reason
            else safety.unavailable(lang),
        frame_ids=frame_ids or [], confidence=0.0,
    )


async def run(audio_path: str, language: str) -> AskResponse:
    started = time.perf_counter()
    checkpoint = started
    await hub.publish("status", "transcribing")
    hint = None if language == "auto" else language
    text, lang, _ = await asyncio.to_thread(stt.transcribe, audio_path, hint)
    log.info("NAZRA_TIMING transcription=%.2fs", time.perf_counter() - checkpoint)
    checkpoint = time.perf_counter()
    if lang not in stt.SUPPORTED:
        lang = hint or "en"

    # Silence or noise: don't search. Rana's /search treats blank text as "newest frames", so the
    # assistant would describe the last view as if it had been asked something.
    if not _has_words(text):
        return AskResponse(transcript=text, language=lang, answer=safety.not_heard(lang), frame_ids=[], confidence=0.0)

    await hub.publish("status", "searching", transcript=text)
    # CLIP search works best in English
    # Current-scene questions use the newest frames, not semantic similarity.
    # Skip the second Whisper pass when the original question clearly asks about now.
    if lang == "en" or routing.is_about_now(text) or routing.historical_seconds(text) is not None:
        search_text = text
    else:
        search_text = await _english(text, audio_path)
    # "Hello, how are you? Where did I see the chair?" -> "Where did I see the chair?"
    search_text = routing.search_query(search_text or text)
    log.info("NAZRA_TIMING translation=%.2fs", time.perf_counter() - checkpoint)
    checkpoint = time.perf_counter()
    # Check the question types on the spoken text AND its English translation: the English rules
    # are the most complete, so an Arabic question is recognised even in phrasings the Arabic
    # rules don't list.
    if routing.is_recent_objects(text) or routing.is_recent_objects(search_text):
        try:
            return await memory_intents.recent_objects(text, lang)
        except (httpx.HTTPError, VLMUnavailable):
            return await _cannot_answer(text, lang, "recent memory unavailable")
    if routing.historical_seconds(text) is None and any(
        rule(t) for rule in (routing.is_last_seen, routing.is_object_location) for t in (text, search_text)
    ):
        try:
            return await memory_intents.last_seen(text, search_text, lang)
        except (httpx.HTTPError, VLMUnavailable):
            return await _cannot_answer(text, lang, "historical search unavailable")
    try:
        frames, confidence, about_now = await _find_frames(text, search_text)
    except httpx.HTTPError as e:  # Rana's laptop off, Tailscale down, vision API stopped
        return await _cannot_answer(text, lang, f"search unavailable: {e!r}")

    log.info("NAZRA_TIMING search=%.2fs", time.perf_counter() - checkpoint)
    checkpoint = time.perf_counter()
    if not frames:
        # about now + nothing in the time window = the camera isn't sending; say that, not "not sure"
        if about_now:
            answer = safety.no_live_view(lang)
        elif routing.historical_seconds(text) is not None or routing.broad_history_range(text) is not None:
            answer = safety.no_saved_observation(lang)
        else:
            answer = safety.not_sure(lang)
        return AskResponse(transcript=text, language=lang, answer=answer, frame_ids=[], confidence=confidence)

    await hub.publish("status", "answering", frames=[f.id for f in frames], about_now=about_now)
    try:
        images = [await fetch_image(f) for f in frames]
    except httpx.HTTPError as e:
        return await _cannot_answer(text, lang, f"frame images unavailable: {e!r}", [f.id for f in frames])
    log.info("NAZRA_TIMING image_fetch=%.2fs", time.perf_counter() - checkpoint)
    checkpoint = time.perf_counter()
    prompt = safety.build_user_prompt(text, lang, frames)
    # words the answer may quote even if they are in another script (signs, the question itself)
    allowed = " ".join([text, *(f.ocr_text for f in frames)])
    answer, issue = "", "empty"
    for _ in range(2):  # one retry with a stricter prompt if the filter fires
        try:
            raw = await vlm.ask_vlm(prompt, images)
        except VLMUnavailable as e:
            # say so honestly instead of failing silently (e.g. no internet during the demo)
            return await _cannot_answer(text, lang, str(e), [f.id for f in frames])
        issue = safety.problem(raw, lang, allowed)
        if issue is None:
            answer = raw.strip()
            break
        prompt += RETRY_NOTE[issue].format(lang=safety.LANG_NAMES.get(lang, "English"))
    log.info("NAZRA_TIMING gemini_and_safety=%.2fs", time.perf_counter() - checkpoint)
    log.info("NAZRA_TIMING total=%.2fs", time.perf_counter() - started)
    blocked = issue is not None
    return AskResponse(
        transcript=text,
        language=lang,
        answer=safety.not_sure(lang) if blocked else answer,
        frame_ids=[f.id for f in frames],
        confidence=0.0 if blocked else min(1.0, confidence),
    )
