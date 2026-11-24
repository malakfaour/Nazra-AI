"""Q&A history behind GET /qa-history, kept in a JSON Lines file so it survives restarts.

Same privacy rule as the frames: entries older than FRAME_RETENTION_HOURS are dropped.
"""
import json
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .config import settings
from .events import now_iso
from .schemas import AskResponse, QAItem

_items: list[QAItem] = []
_lock = threading.Lock()


def _path() -> Path:
    return Path(settings.qa_history_file)


def _fresh(item: QAItem, now: datetime) -> bool:
    try:
        asked = datetime.fromisoformat(item.asked_at.replace("Z", "+00:00"))
    except ValueError:
        return False
    return now - asked <= timedelta(hours=settings.retention_hours)


def load() -> None:
    """Read the file, drop expired or broken lines, and rewrite it."""
    now = datetime.now(timezone.utc)
    items: list[QAItem] = []
    p = _path()
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            try:
                item = QAItem.model_validate_json(line)
            except ValueError:
                continue
            if _fresh(item, now):
                items.append(item)
    with _lock:
        _items[:] = items
        _write_all()


def _write_all() -> None:
    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("".join(i.model_dump_json() + "\n" for i in _items), encoding="utf-8")


def add(result: AskResponse) -> QAItem:
    with _lock:
        item = QAItem(id=(_items[-1].id + 1) if _items else 1, asked_at=now_iso(), **result.model_dump())
        _items.append(item)
        p = _path()
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as f:
            f.write(item.model_dump_json() + "\n")
    return item


def recent(limit: int = 50) -> list[QAItem]:
    """Newest first, without expired entries."""
    now = datetime.now(timezone.utc)
    with _lock:
        return [i for i in reversed(_items) if _fresh(i, now)][:limit]
