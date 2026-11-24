"""The real /ask pipeline: audio -> Whisper -> search -> VLM -> safety filter -> answer."""
import asyncio
import logging
from datetime import datetime, timedelta, timezone

import httpx

from . import routing, safety, stt
from .config import settings
from .events import hub
from .schemas import AskResponse
from .search import Frame, fetch_image, search_frames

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


async def _find_frames(question: str, search_text: str) -> tuple[list[Frame], float, bool]:
    """Return (frames, confidence, about_now). Empty frames means "I'm not sure".

    question = as spoken (any language), search_text = cleaned English text for CLIP.
    """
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


def _has_words(text: str) -> bool:
    return any(ch.isalpha() for ch in text)


async def _cannot_answer(text: str, lang: str, reason: str, frame_ids: list[int] | None = None) -> AskResponse:
    """A spoken 'sorry, not now' instead of an HTTP 500 the user would never hear."""
    log.warning("Cannot answer %r: %s", text, reason)  # shows in the uvicorn terminal
    await hub.publish("status", "error", reason=reason[:200])
    return AskResponse(
        transcript=text, language=lang, answer=safety.unavailable(lang),
        frame_ids=frame_ids or [], confidence=0.0,
    )


async def run(audio_path: str, language: str) -> AskResponse:
    await hub.publish("status", "transcribing")
    hint = None if language == "auto" else language
    text, lang, _ = await asyncio.to_thread(stt.transcribe, audio_path, hint)
    if lang not in stt.SUPPORTED:
        lang = hint or "en"

    # Silence or noise: don't search. Rana's /search treats blank text as "newest frames", so the
    # assistant would describe the last view as if it had been asked something.
    if not _has_words(text):
        return AskResponse(transcript=text, language=lang, answer=safety.not_heard(lang), frame_ids=[], confidence=0.0)

    await hub.publish("status", "searching", transcript=text)
    # CLIP search works best in English
    search_text = text if lang == "en" else await asyncio.to_thread(stt.translate_to_english, audio_path)
    # "Hello, how are you? Where did I see the chair?" -> "Where did I see the chair?"
    search_text = routing.search_query(search_text or text)
    try:
        frames, confidence, about_now = await _find_frames(text, search_text)
    except httpx.HTTPError as e:  # Rana's laptop off, Tailscale down, vision API stopped
        return await _cannot_answer(text, lang, f"search unavailable: {e!r}")

    if not frames:
        # about now + nothing in the time window = the camera isn't sending; say that, not "not sure"
        answer = safety.no_live_view(lang) if about_now else safety.not_sure(lang)
        return AskResponse(transcript=text, language=lang, answer=answer, frame_ids=[], confidence=confidence)

    await hub.publish("status", "answering", frames=[f.id for f in frames], about_now=about_now)
    from .vlm import VLMUnavailable, ask_vlm

    try:
        images = [await fetch_image(f) for f in frames]
    except httpx.HTTPError as e:
        return await _cannot_answer(text, lang, f"frame images unavailable: {e!r}", [f.id for f in frames])
    prompt = safety.build_user_prompt(text, lang, frames)
    # words the answer may quote even if they are in another script (signs, the question itself)
    allowed = " ".join([text, *(f.ocr_text for f in frames)])
    answer, issue = "", "empty"
    for _ in range(2):  # one retry with a stricter prompt if the filter fires
        try:
            raw = await ask_vlm(prompt, images)
        except VLMUnavailable as e:
            # say so honestly instead of failing silently (e.g. no internet during the demo)
            return await _cannot_answer(text, lang, str(e), [f.id for f in frames])
        issue = safety.problem(raw, lang, allowed)
        if issue is None:
            answer = raw.strip()
            break
        prompt += RETRY_NOTE[issue].format(lang=safety.LANG_NAMES.get(lang, "English"))
    blocked = issue is not None
    return AskResponse(
        transcript=text,
        language=lang,
        answer=safety.not_sure(lang) if blocked else answer,
        frame_ids=[f.id for f in frames],
        confidence=0.0 if blocked else min(1.0, confidence),
    )
