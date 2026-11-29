"""Frame grabber (Rana): pull about 1 frame per second from the phone stream and post it to /ingest/frame.

    python grabber.py                                  # rtsp://localhost:8554/phone from .env
    python grabber.py --source samples/door.mp4        # test with a video file, plays in real time
    python grabber.py --source rtsp://<pc-ip>:8554/phone --device phone --api http://localhost:8001

FFmpeg does the decoding (it must be on PATH, or set FFMPEG_BIN). It prints one JPEG per sample interval
(FRAME_SAMPLE_INTERVAL_S, default 1 s) into a pipe. A reader thread keeps only the NEWEST frame, and the
sender posts it as soon as the API is free, so if OCR/CLIP on the CPU falls behind, old frames are
skipped instead of queueing (README 6b). If the stream is not up yet, or drops, it retries every 3 s.
"""
import argparse
import os
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
SOI, EOI = b"\xff\xd8", b"\xff\xd9"


def iter_jpegs(stream, chunk: int = 65536):
    """Split a byte stream of back-to-back JPEGs (FFmpeg mjpeg over a pipe) into single JPEG byte strings."""
    read = getattr(stream, "read1", stream.read)  # read1 returns what is available instead of waiting for `chunk` bytes
    buf = b""
    while True:
        data = read(chunk)
        if not data:
            return
        buf += data
        while True:
            start = buf.find(SOI)
            if start < 0:
                buf = buf[-1:] if buf.endswith(b"\xff") else b""  # keep a start marker split across reads
                break
            end = buf.find(EOI, start + 2)
            if end < 0:
                buf = buf[start:]
                break
            yield buf[start:end + 2]
            buf = buf[end + 2:]


class Latest:
    """A one-slot mailbox: a new frame replaces an unsent one (counted as dropped)."""

    def __init__(self):
        self._cv = threading.Condition()
        self._item = None
        self.closed = False
        self.dropped = 0

    def put(self, item) -> None:
        with self._cv:
            if self._item is not None:
                self.dropped += 1
            self._item = item
            self._cv.notify()

    def close(self) -> None:
        with self._cv:
            self.closed = True
            self._cv.notify()

    def take(self, timeout: float = 1.0):
        with self._cv:
            self._cv.wait_for(lambda: self._item is not None or self.closed, timeout)
            item, self._item = self._item, None
            return item


def ffmpeg_cmd(source: str, interval_s: float, ffmpeg_bin: str = "ffmpeg") -> list[str]:
    cmd = [ffmpeg_bin, "-hide_banner", "-loglevel", "error"]
    cmd += ["-rtsp_transport", "tcp"] if source.startswith("rtsp") else ["-re"]  # -re: play files in real time
    return cmd + ["-i", source, "-vf", f"fps=1/{interval_s}", "-q:v", "3", "-f", "image2pipe", "-vcodec", "mjpeg", "-"]


def run(source: str, interval_s: float, send, stop: threading.Event, reconnect_s: float = 3,
        ffmpeg_bin: str = "ffmpeg") -> dict:
    """Read frames from `source` and call send(jpeg_bytes, captured_at) for the newest one whenever free.
    Returns counters. A file source ends when the file ends; a stream source retries until `stop` is set."""
    is_file = not source.lower().startswith(("rtsp", "rtmp", "http"))
    latest = Latest()
    stats = {"sent": 0}

    def reader():
        try:
            while not stop.is_set():
                try:
                    proc = subprocess.Popen(ffmpeg_cmd(source, interval_s, ffmpeg_bin), stdout=subprocess.PIPE)
                except FileNotFoundError:
                    print("FFmpeg not found. Install it (winget install Gyan.FFmpeg) and restart the terminal.",
                          file=sys.stderr)
                    return
                try:
                    for jpeg in iter_jpegs(proc.stdout):
                        latest.put((jpeg, datetime.now(timezone.utc)))
                        if stop.is_set():
                            break
                finally:
                    proc.kill()
                    proc.wait()
                if is_file or stop.is_set():
                    return
                print(f"stream not available; retrying in {reconnect_s:g} s", file=sys.stderr)
                stop.wait(reconnect_s)
        finally:
            latest.close()

    threading.Thread(target=reader, name="reader", daemon=True).start()
    while True:
        item = latest.take(timeout=0.5)
        if item is None:
            if latest.closed:
                break
            if stop.is_set():
                break
            continue
        send(*item)
        stats["sent"] += 1
    stats["dropped"] = latest.dropped
    return stats


def make_sender(api: str, device_id: str, counts: dict):
    client = httpx.Client(base_url=api, timeout=180)  # CPU OCR can take a while
    max_age_s = float(os.getenv("FRAME_SEND_MAX_AGE_S", "30"))

    def send(jpeg: bytes, captured_at: datetime) -> None:
        age_s = (datetime.now(timezone.utc) - captured_at).total_seconds()
        if age_s > max_age_s:
            counts["stale"] = counts.get("stale", 0) + 1
            print(f"NAZRA_MEMORY_INGEST status=stale age_s={age_s:.1f}", file=sys.stderr)
            return
        started = time.perf_counter()
        try:
            r = client.post("/ingest/frame", files={"image": ("frame.jpg", jpeg, "image/jpeg")},
                            data={"timestamp": captured_at.isoformat(), "device_id": device_id})
            r.raise_for_status()
            body = r.json()
        except (httpx.HTTPError, ValueError) as e:
            counts["errors"] = counts.get("errors", 0) + 1
            print(f"NAZRA_MEMORY_INGEST status=api_error age_s={age_s:.1f} duration_s={time.perf_counter()-started:.2f} reason={type(e).__name__}", file=sys.stderr)
            return
        key = "stored" if body["stored"] else body["reason"]
        counts[key] = counts.get(key, 0) + 1
        print(f"NAZRA_MEMORY_INGEST status={key} id={body['frame_id']} age_s={age_s:.1f} duration_s={time.perf_counter()-started:.2f}")

    return send


def main(argv=None) -> int:
    load_dotenv(ROOT / ".env")
    env = os.environ.get
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", default=f"rtsp://{env('MEDIAMTX_HOST', 'localhost')}:"
                                        f"{env('MEDIAMTX_RTSP_PORT', '8554')}/{env('STREAM_PATH', 'phone')}")
    ap.add_argument("--api", default=f"http://localhost:{env('VISION_PORT', '8001')}")
    ap.add_argument("--device", default="phone")
    ap.add_argument("--interval", type=float, default=float(env("FRAME_SAMPLE_INTERVAL_S", "1")))
    args = ap.parse_args(argv)

    counts: dict = {}
    stop = threading.Event()
    print(f"Grabbing {args.source} every {args.interval:g} s -> {args.api} (Ctrl+C to stop)")
    try:
        stats = run(args.source, args.interval, make_sender(args.api, args.device, counts), stop,
                    ffmpeg_bin=env("FFMPEG_BIN", "ffmpeg"))
    except KeyboardInterrupt:
        stop.set()
        stats = {}
    print(f"Done. sent={stats.get('sent', '?')} skipped-while-busy={stats.get('dropped', '?')} results={counts}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
