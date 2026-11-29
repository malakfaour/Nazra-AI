"""Bounded, visually verified last-seen retrieval."""
from datetime import datetime, timedelta, timezone
import logging
import re
import time
from zoneinfo import ZoneInfo

from . import safety
from .config import settings
from .schemas import AskResponse
from .search import fetch_image, search_frames
from .vlm import ask_vlm

log = logging.getLogger("uvicorn.error")


def _stamp(value: str) -> datetime | None:
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)
    except (ValueError, AttributeError):
        return None


def _relative(stamp: datetime, lang: str, now: datetime) -> str:
    if lang != "ar":
        return safety.how_long_ago(stamp.isoformat(), now)
    if (now - stamp).total_seconds() < 45:
        return "قبل لحظات"
    minutes = max(1, round((now - stamp).total_seconds() / 60))
    if minutes < 60:
        return f"قبل {minutes} دقيقة تقريبًا"
    return f"قبل {max(1, round(minutes / 60))} ساعة تقريبًا"


def _object_query(search_text: str) -> str:
    """Remove question scaffolding so CLIP and object labels focus on the object."""
    cleaned = re.sub(r"[?.!,]", "", search_text).strip()
    match = re.search(r"(?:where (?:is|was)|where did i last see|when did i last see|"
                      r"have you seen|did i see|find)\s+(?:my|the|your)?\s*(.+)", cleaned, re.I)
    if match:
        return re.sub(r"\s+(?:today|yesterday|earlier)$", "", match.group(1), flags=re.I).strip()
    return cleaned


async def last_seen(question: str, search_text: str, language: str) -> AskResponse:
    started = time.perf_counter()
    now = datetime.now(timezone.utc)
    today = "today" in search_text.lower() or "اليوم" in question
    start = now.astimezone(ZoneInfo("Asia/Beirut")).replace(hour=0, minute=0, second=0, microsecond=0)
    candidates = await search_frames(_object_query(search_text), k=20,
        start=start.astimezone(timezone.utc).isoformat() if today else None,
        end=now.isoformat(), order="relevant_recent", text_original=question)
    plausible = [(stamp, frame) for frame in candidates if (stamp := _stamp(frame.timestamp)) is not None
                 and stamp <= now and frame.score >= settings.search_min_score]
    plausible.sort(key=lambda item: item[0], reverse=True)
    log.info("NAZRA_MEMORY_SEARCH kind=last_seen candidates=%d relevant=%d newest_age_s=%s",
             len(candidates), len(plausible),
             round((now - plausible[0][0]).total_seconds()) if plausible else "none")
    for stamp, frame in plausible[:6]:
        image = await fetch_image(frame)
        prompt = (f"Question: {question}\nDoes this image visibly contain the object asked about? "
                  "Reply exactly NOT_FOUND if it is absent, obscured, or uncertain. "
                  f"Otherwise begin FOUND: and describe the object and its image position briefly in {safety.LANG_NAMES[language]}. "
                  "This is an older saved frame. Describe only what appeared in that frame. "
                  "Do not say the object is there now, is being used now, or is still at that location. "
                  "Do not infer reachability or distance.")
        raw = (await ask_vlm(prompt, [image])).strip()
        if not raw.upper().startswith("FOUND:"):
            continue
        detail = raw.split(":", 1)[1].strip()
        if re.search(r"\b(?:now|right now|currently|still|you are|you're|at present)\b|"
                     r"(?:الان|الآن|حاليا|حالياً|ما زال|مازال|تستخدمه الان)", detail, re.I):
            continue
        if safety.problem(detail, language, question + " " + frame.ocr_text):
            continue
        when = _relative(stamp, language, now)
        answer = (f"آخر مرة رأيت {detail} كانت {when}." if language == "ar"
                  else f"I last saw {detail} {when}.")
        log.info("NAZRA_MEMORY_SEARCH kind=last_seen status=verified id=%d age_s=%.1f duration_s=%.2f",
                 frame.id, (now - stamp).total_seconds(), time.perf_counter() - started)
        return AskResponse(transcript=question, language=language, answer=answer,
                           frame_ids=[frame.id], confidence=min(1.0, frame.score))
    log.info("NAZRA_MEMORY_SEARCH kind=last_seen status=no_verified_match duration_s=%.2f",
             time.perf_counter() - started)
    return AskResponse(transcript=question, language=language,
                       answer=safety.not_sure(language), frame_ids=[], confidence=0.0)


async def recent_objects(question: str, language: str) -> AskResponse:
    now = datetime.now(timezone.utc)
    earliest = now - timedelta(minutes=10)
    found = await search_frames("", k=3, start=earliest.isoformat(), end=now.isoformat(), order="recent")
    frames = [frame for frame in found if (stamp := _stamp(frame.timestamp)) is not None
              and earliest <= stamp <= now]
    if not frames:
        return AskResponse(transcript=question, language=language,
                           answer=safety.not_sure(language), frame_ids=[], confidence=0)
    images = [await fetch_image(frame) for frame in frames]
    prompt = ("List only objects visibly present in these recently captured images. "
              "Do not infer missing objects or identify people. If nothing can be identified, say you are not sure. "
              f"Answer briefly in {safety.LANG_NAMES[language]}.")
    answer = (await ask_vlm(prompt, images)).strip()
    if safety.problem(answer, language):
        answer = safety.not_sure(language)
    return AskResponse(transcript=question, language=language, answer=answer,
                       frame_ids=[frame.id for frame in frames],
                       confidence=0 if answer == safety.not_sure(language) else 1)
