"""Client for Rana's POST /search (vision/README.md, port 8001).

Request : {"text": str (English), "start": iso|null, "end": iso|null, "k": int,
           "order": "score" | "recent" | "relevant_recent", "text_original": str (optional)}
          text_original = the question as spoken (e.g. Arabic): Rana matches it against the OCR text
          too and keeps the better score, so an Arabic question can find an Arabic sign. CLIP uses "text".
Response: {"frames": [{"id": int, "timestamp": iso, "score": float 0-1,
                       "ocr_text": str, "objects": [str], "image_url": str}]}, ordered by request.
          order="recent" returns the newest k frames in [start, end] with score 1.0.
          order="relevant_recent" returns relevant candidates newest first for visual verification.
Image bytes: GET {SEARCH_URL}{image_url}  (e.g. /frames/42/image)
"""
from datetime import datetime, timezone
from pathlib import Path

import httpx
from pydantic import BaseModel

from .config import settings


class Frame(BaseModel):
    id: int
    timestamp: str
    score: float
    ocr_text: str = ""
    objects: list[str] = []
    image_url: str | None = None
    image_path: str | None = None  # MOCK_SEARCH only, not part of the contract


async def search_frames(
    text: str,
    k: int = 3,
    start: str | None = None,
    end: str | None = None,
    order: str = "score",
    text_original: str | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> list[Frame]:
    if settings.mock_search:
        return _mock_frames(k)
    body = {"text": text, "start": start, "end": end, "k": k, "order": order}
    if text_original and text_original.strip() != text.strip():
        body["text_original"] = text_original
    async with httpx.AsyncClient(base_url=settings.search_url, timeout=10, transport=transport) as c:
        r = await c.post("/search", json=body)
        r.raise_for_status()
        return [Frame(**f) for f in r.json()["frames"]]


async def fetch_image(frame: Frame, transport: httpx.AsyncBaseTransport | None = None) -> bytes:
    if frame.image_path:
        return Path(frame.image_path).read_bytes()
    async with httpx.AsyncClient(base_url=settings.search_url, timeout=10, transport=transport) as c:
        r = await c.get(frame.image_url)
        r.raise_for_status()
        return r.content


def _mock_frames(k: int) -> list[Frame]:
    """Use the test images you collected on Day 3 so Whisper + VLM can be tested end to end."""
    exts = {".jpg", ".jpeg", ".png", ".webp"}
    files = sorted(p for p in settings.test_images_dir.glob("*") if p.suffix.lower() in exts)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return [
        Frame(id=i, timestamp=now, score=0.9, image_path=str(p)) for i, p in enumerate(files[:k], 1)
    ]
