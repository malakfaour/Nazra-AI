"""Retention job (Rana): delete frames (database rows AND files) older than FRAME_RETENTION_HOURS.

Age is measured from when the server stored the frame (ingested_at), not from the phone's timestamp,
so a wrong phone clock can neither keep frames longer than promised nor delete them early.
Runs in a background thread every RETENTION_INTERVAL_S seconds (default 300) once the API is up.
"""
import logging
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

log = logging.getLogger("retention")


def _inside(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def purge(store, hours: float, storage_root: Path, now: datetime | None = None) -> int:
    """Delete rows older than `hours`, then their JPEG and thumbnail files. Returns how many frames went.

    Only files inside storage_root are ever removed. A file that is already gone is not an error.
    """
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(hours=hours)
    deleted = store.delete_older_than(cutoff)  # [(image_path, thumb_path), ...]
    for paths in deleted:
        for p in paths:
            if not p:
                continue
            path = Path(p)
            if not _inside(path, storage_root):
                log.warning("not deleting %s: outside the frame folder", p)
                continue
            try:
                path.unlink(missing_ok=True)
            except OSError as e:
                log.warning("could not delete %s: %s", p, e)
    return len(deleted)


def start_background(store, hours: float, storage_root: Path, interval_s: float = 300) -> threading.Event:
    """Run purge() now and then every interval_s seconds. Set the returned event to stop."""
    stop = threading.Event()

    def loop():
        while not stop.is_set():
            try:
                n = purge(store, hours, storage_root)
                if n:
                    log.info("retention: deleted %d frame(s) older than %s h", n, hours)
            except Exception:  # keep the job alive if the database blips
                log.exception("retention run failed")
            stop.wait(interval_s)

    threading.Thread(target=loop, name="retention", daemon=True).start()
    return stop
