"""What the app shows about visual memory: frame thumbnails and a summary card.

The app talks only to this backend; these endpoints read Rana's vision service (SEARCH_URL).
Frames there are already face-blurred at ingest (vision/face_blur.py).
"""
from collections import Counter
from datetime import datetime, timedelta, timezone

import httpx
from pydantic import BaseModel, Field

from . import history
from .config import settings

RECENT_OBJECTS_WINDOW = timedelta(minutes=30)


class MemorySummary(BaseModel):
    vision_online: bool = Field(description="False when the vision service can't be reached")
    frames_recent: int = Field(description="Frames remembered within FRAME_RETENTION_HOURS")
    latest_frame_id: int | None = None
    latest_frame_at: str | None = Field(None, description="ISO 8601 UTC")
    recent_objects: list[str] = Field(default_factory=list, description="Most frequent labels, last 30 min")
    questions_today: int = Field(description="Questions answered in the last 24 hours")


class FrameUnavailable(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


async def frame_image(frame_id: int, thumb: bool = False, transport: httpx.AsyncBaseTransport | None = None) -> bytes:
    """JPEG bytes of a stored (face-blurred) frame from the vision service."""
    params = {"thumb": "true"} if thumb else None
    try:
        async with httpx.AsyncClient(base_url=settings.search_url, timeout=10, transport=transport) as c:
            r = await c.get(f"/frames/{frame_id}/image", params=params)
    except httpx.HTTPError as e:
        raise FrameUnavailable(503, f"vision service unreachable: {e!r}") from e
    if r.status_code == 404:
        raise FrameUnavailable(404, "frame not found (it may have been deleted after 4 hours)")
    if r.status_code != 200:
        raise FrameUnavailable(502, f"vision service returned HTTP {r.status_code}")
    return r.content


def _stamp(value: str | None) -> datetime | None:
    try:
        t = datetime.fromisoformat((value or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _questions_today(now: datetime) -> int:
    day_ago = now - timedelta(hours=24)
    return sum(1 for q in history.recent(10_000) if (t := _stamp(q.asked_at)) and t >= day_ago)


async def summary(now: datetime | None = None, transport: httpx.AsyncBaseTransport | None = None) -> MemorySummary:
    now = now or datetime.now(timezone.utc)
    questions = _questions_today(now)
    if settings.mock_search:
        return MemorySummary(vision_online=False, frames_recent=0, questions_today=questions)
    start = (now - timedelta(hours=settings.retention_hours)).isoformat(timespec="seconds")
    try:
        async with httpx.AsyncClient(base_url=settings.search_url, timeout=10, transport=transport) as c:
            r = await c.get("/frames", params={"start": start, "limit": 500})
            r.raise_for_status()
            frames = r.json().get("frames", [])
    except (httpx.HTTPError, ValueError):
        return MemorySummary(vision_online=False, frames_recent=0, questions_today=questions)

    dated = [(f, _stamp(f.get("timestamp"))) for f in frames]
    dated = [(f, t) for f, t in dated if t is not None]
    dated.sort(key=lambda ft: ft[1], reverse=True)
    latest = dated[0] if dated else None
    recent_cut = now - RECENT_OBJECTS_WINDOW
    counts = Counter(o for f, t in dated if t >= recent_cut for o in f.get("objects") or [])
    return MemorySummary(
        vision_online=True,
        frames_recent=len(dated),
        latest_frame_id=latest[0]["id"] if latest else None,
        latest_frame_at=latest[1].isoformat(timespec="seconds") if latest else None,
        recent_objects=[name for name, _ in counts.most_common(6)],
        questions_today=questions,
    )
