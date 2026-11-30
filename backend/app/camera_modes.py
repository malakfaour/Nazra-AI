"""Still-image answers and bounded, polled live descriptions."""
import asyncio
import io
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

import httpx
from fastapi import HTTPException
from PIL import Image, ImageChops, ImageOps, ImageStat, UnidentifiedImageError
from pydantic import BaseModel

from . import face_blur, safety
from .config import settings
from .search import Frame, fetch_image, search_frames
from .vlm import VLMUnavailable, ask_vlm


class Description(BaseModel):
    status: str
    answer: str | None = None
    language: str
    frame_id: int | None = None
    captured_at: str | None = None
    session_id: str | None = None


def normalized_image(data: bytes) -> bytes:
    """Validate a bounded upload, apply EXIF orientation, and strip metadata."""
    if not data or len(data) > settings.capture_max_bytes:
        raise HTTPException(413, "image is empty or too large")
    try:
        with Image.open(io.BytesIO(data)) as source:
            source.verify()
        with Image.open(io.BytesIO(data)) as source:
            image = ImageOps.exif_transpose(source).convert("RGB")
            if image.width < 16 or image.height < 16 or image.width * image.height > 24_000_000:
                raise HTTPException(400, "image dimensions are invalid")
            image.thumbnail((settings.vlm_max_side, settings.vlm_max_side))
            # Privacy: blur faces before the photo goes to Gemini or into history. Fail closed.
            try:
                image, _ = face_blur.blur_faces(image)
            except face_blur.FaceBlurUnavailable as exc:
                raise HTTPException(503, "face blurring is unavailable; image not used") from exc
            output = io.BytesIO()
            image.save(output, "JPEG", quality=85)
            return output.getvalue()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise HTTPException(400, "image is not a readable picture") from exc


async def describe(data: bytes, language: str, question: str | None = None,
                   task: str = "describe") -> str:
    if task == "read_text":
        prompt = ("Transcribe only legible text in reading order. Output the text itself, with its "
                  "original script, numbers, punctuation, and line breaks. Do not describe the screen, "
                  "page, sign, or surroundings. Do not preface with 'Text reads' or similar words. "
                  "Do not translate, summarize, paraphrase, or guess unclear words. "
                  "If no text is legible, reply exactly NO_TEXT.")
    else:
        prompt = (question or ("صِف ما تراه الآن باختصار." if language == "ar" else "Briefly describe what is visible.")).strip()
    if task != "read_text":
        prompt += f"\nAnswer in {safety.LANG_NAMES[language]}."
    for attempt in range(2):
        raw = await ask_vlm(prompt, [data])
        cleaned = raw.strip()
        if task == "read_text":
            if cleaned.upper().startswith("NO_TEXT"):
                return "لم أتمكن من قراءة نص واضح." if language == "ar" else "I couldn't read any clear text."
            cleaned = re.sub(r"(?is)^(?:a |the )?(?:computer |phone )?"
                             r"(?:screen|image|paper|sign|page) (?:displays|shows|contains) "
                             r"(?:text )?(?:that )?(?:reads|says)\s*[:：]?\s*", "", cleaned)
            # Literal sign text may contain words forbidden in generated safety claims.
            return cleaned if cleaned else safety.not_sure(language)
        issue = safety.problem(cleaned, language, question or "")
        if issue is None:
            return cleaned
        if attempt == 0:
            prompt += ("\nOnly describe visible evidence. Reply in the requested language. "
                       "If uncertain, say so. Do not make safety claims.")
    return safety.not_sure(language)


def _fingerprint(data: bytes) -> Image.Image:
    with Image.open(io.BytesIO(data)) as source:
        return ImageOps.exif_transpose(source).convert("RGB").resize((32, 32))


def meaningful_change(previous: Image.Image | None, current: Image.Image) -> bool:
    if previous is None:
        return True
    delta = ImageStat.Stat(ImageChops.difference(previous, current)).mean
    return max(delta) / 255 >= settings.live_change_threshold


def _frame_time(frame: Frame) -> datetime | None:
    try:
        value = datetime.fromisoformat(frame.timestamp.replace("Z", "+00:00"))
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    except (AttributeError, ValueError):
        return None


@dataclass
class LiveSession:
    language: str
    started_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    last_active: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    paused: bool = False
    last_check: datetime | None = None
    last_frame_id: int | None = None
    last_image: Image.Image | None = None
    last_answer: str | None = None
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    active_description: asyncio.Task[str] | None = None


class LiveSessions:
    def __init__(self):
        self.sessions: dict[str, LiveSession] = {}

    def start(self, language: str) -> Description:
        cutoff = datetime.now(timezone.utc) - timedelta(minutes=10)
        for old_id, old in list(self.sessions.items()):
            if old.last_active < cutoff:
                old.paused = True
                self.sessions.pop(old_id, None)
        session_id = uuid.uuid4().hex
        self.sessions[session_id] = LiveSession(language)
        return Description(status="started", language=language, session_id=session_id)

    def get(self, session_id: str) -> LiveSession:
        session = self.sessions.get(session_id)
        if session is None or session.last_active < datetime.now(timezone.utc) - timedelta(minutes=10):
            self.sessions.pop(session_id, None)
            raise HTTPException(404, "live session not found")
        session.last_active = datetime.now(timezone.utc)
        return session

    def pause(self, session_id: str) -> Description:
        session = self.get(session_id)
        session.paused = True
        if session.active_description is not None:
            session.active_description.cancel()
        return Description(status="paused", language=session.language, session_id=session_id)

    def resume(self, session_id: str) -> Description:
        session = self.get(session_id)
        session.paused = False
        session.last_check = None
        return Description(status="resumed", language=session.language, session_id=session_id)

    def stop(self, session_id: str) -> Description:
        session = self.sessions.pop(session_id, None)
        if session is None:
            raise HTTPException(404, "live session not found")
        session.paused = True
        if session.active_description is not None:
            session.active_description.cancel()
        return Description(status="stopped", language=session.language, session_id=session_id)

    async def submit_frame(self, session_id: str, data: bytes) -> Description:
        """Describe the phone's freshly captured still, independently of Vision ingestion lag."""
        session = self.get(session_id)
        async with session.lock:
            if self.sessions.get(session_id) is not session:
                raise HTTPException(404, "live session not found")
            if session.paused:
                return Description(status="paused", language=session.language, session_id=session_id)
            now = datetime.now(timezone.utc)
            if session.last_check and (now - session.last_check).total_seconds() < settings.live_interval_s:
                return Description(status="rate_limited", language=session.language, session_id=session_id)
            session.last_check = now
            image = _fingerprint(data)
            if not meaningful_change(session.last_image, image):
                return Description(status="unchanged", language=session.language, session_id=session_id)
            description = asyncio.create_task(describe(data, session.language))
            session.active_description = description
            try:
                answer = await description
            except asyncio.CancelledError:
                return Description(status="paused", language=session.language, session_id=session_id)
            except VLMUnavailable:
                return Description(status="unavailable", answer=safety.unavailable(session.language),
                                   language=session.language, session_id=session_id)
            finally:
                session.active_description = None
            if self.sessions.get(session_id) is not session or session.paused:
                return Description(status="paused", language=session.language, session_id=session_id)
            session.last_image = image
            if answer == safety.not_sure(session.language):
                return Description(status="uncertain", language=session.language, session_id=session_id)
            if re.sub(r"\W+", "", answer).casefold() == re.sub(r"\W+", "", session.last_answer or "").casefold():
                return Description(status="unchanged", language=session.language, session_id=session_id)
            session.last_answer = answer
            return Description(status="description", answer=answer, language=session.language,
                               captured_at=now.isoformat(), session_id=session_id)

    async def next(self, session_id: str) -> Description:
        session = self.get(session_id)
        async with session.lock:
            if self.sessions.get(session_id) is not session:
                raise HTTPException(404, "live session not found")
            if session.paused:
                return Description(status="paused", language=session.language, session_id=session_id)
            now = datetime.now(timezone.utc)
            if session.last_check and (now - session.last_check).total_seconds() < settings.live_interval_s:
                return Description(status="rate_limited", language=session.language, session_id=session_id)
            session.last_check = now
            try:
                earliest = max(session.started_at, now - timedelta(seconds=settings.live_fresh_s))
                candidates = await search_frames("", k=1,
                    start=earliest.isoformat(),
                    end=now.isoformat(), order="recent")
                frame = candidates[0] if candidates else None
                captured = _frame_time(frame) if frame else None
                if frame is None or captured is None or not earliest <= captured <= now:
                    return Description(status="waiting", language=session.language, session_id=session_id)
                if frame.id == session.last_frame_id:
                    return Description(status="unchanged", language=session.language, session_id=session_id)
                data = await fetch_image(frame)
                image = _fingerprint(data)
                if not meaningful_change(session.last_image, image):
                    session.last_frame_id = frame.id
                    return Description(status="unchanged", language=session.language, session_id=session_id)
                description = asyncio.create_task(describe(data, session.language))
                session.active_description = description
                try:
                    answer = await description
                except asyncio.CancelledError:
                    return Description(status="paused", language=session.language, session_id=session_id)
                finally:
                    session.active_description = None
                if self.sessions.get(session_id) is not session or session.paused:
                    return Description(status="paused", language=session.language, session_id=session_id)
                session.last_frame_id = frame.id
                session.last_image = image
                if answer == safety.not_sure(session.language):
                    return Description(status="uncertain", language=session.language, session_id=session_id)
                if re.sub(r"\W+", "", answer).casefold() == re.sub(r"\W+", "", session.last_answer or "").casefold():
                    return Description(status="unchanged", language=session.language, session_id=session_id)
                session.last_answer = answer
                return Description(status="description", answer=answer, language=session.language,
                                   frame_id=frame.id, captured_at=captured.isoformat(), session_id=session_id)
            except (httpx.HTTPError, VLMUnavailable, UnidentifiedImageError, OSError, ValueError):
                return Description(status="unavailable", answer=safety.unavailable(session.language),
                                   language=session.language, session_id=session_id)


live_sessions = LiveSessions()
