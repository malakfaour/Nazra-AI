import io
import shutil
import subprocess
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest
from PIL import Image

import grabber
from grabber import Latest, ffmpeg_cmd, iter_jpegs, run

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")


def _jpeg(color):
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), color).save(buf, "JPEG")
    return buf.getvalue()


class _Chunks:
    """A stream that hands out data in awkward small pieces, like a pipe does."""

    def __init__(self, data, size):
        self.data, self.size = data, size

    def read(self, _n):
        piece, self.data = self.data[:self.size], self.data[self.size:]
        return piece


def test_iter_jpegs_splits_back_to_back_images_across_chunk_boundaries():
    a, b, c = _jpeg("red"), _jpeg("green"), _jpeg("blue")
    for size in (1, 7, 100, 10_000):
        assert list(iter_jpegs(_Chunks(a + b + c, size))) == [a, b, c]


def test_iter_jpegs_ignores_a_truncated_tail():
    a = _jpeg("red")
    assert list(iter_jpegs(_Chunks(a + _jpeg("green")[:20], 16))) == [a]


def test_latest_keeps_only_the_newest_and_counts_drops():
    m = Latest()
    m.put(1)
    m.put(2)
    m.put(3)
    assert m.take(0.1) == 3 and m.dropped == 2
    assert m.take(0.05) is None


def test_ffmpeg_command_differs_for_streams_and_files():
    stream = ffmpeg_cmd("rtsp://localhost:8554/phone", 1)
    assert "-rtsp_transport" in stream and "-re" not in stream and "fps=1/1" in stream
    file = ffmpeg_cmd("clip.mp4", 2)
    assert "-re" in file and "-rtsp_transport" not in file and "fps=1/2" in file


@pytest.fixture
def video(tmp_path):
    out = tmp_path / "clip.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=duration=4:size=320x240:rate=10",
                    "-pix_fmt", "yuv420p", str(out)], check=True)
    return str(out)


@needs_ffmpeg
def test_grabs_about_one_valid_jpeg_per_second_from_a_video_file(video):
    got = []
    stats = run(video, 1, lambda jpeg, ts: got.append((jpeg, ts)), threading.Event())
    assert 3 <= len(got) <= 5 and stats["sent"] == len(got)
    for jpeg, ts in got:
        assert Image.open(io.BytesIO(jpeg)).size == (320, 240) and ts.tzinfo is not None
    assert got == sorted(got, key=lambda g: g[1])


@needs_ffmpeg
def test_slow_sender_skips_old_frames_instead_of_queueing(video):
    got = []

    def slow(jpeg, ts):
        got.append(ts)
        time.sleep(1.8)

    stats = run(video, 0.5, slow, threading.Event())  # ~8 frames offered, each send takes 1.8 s
    assert stats["dropped"] >= 2 and len(got) < 8


@needs_ffmpeg
def test_missing_stream_retries_until_stopped():
    stop = threading.Event()
    threading.Timer(1.5, stop.set).start()
    t0 = time.time()
    stats = run("rtsp://127.0.0.1:9/nothing", 1, lambda *a: None, stop, reconnect_s=0.2)
    assert stats["sent"] == 0 and time.time() - t0 < 6


def test_missing_ffmpeg_binary_ends_cleanly(capsys):
    stats = run("clip.mp4", 1, lambda *a: None, threading.Event(), ffmpeg_bin="no-such-ffmpeg-binary")
    assert stats["sent"] == 0
    assert "FFmpeg not found" in capsys.readouterr().err


def test_stale_mailbox_frame_is_not_sent_to_vision(monkeypatch):
    calls = []
    class Client:
        def __init__(self, **kwargs): pass
        def post(self, *args, **kwargs): calls.append(args)
    monkeypatch.setattr(grabber.httpx, "Client", Client)
    counts = {}
    send = grabber.make_sender("http://localhost:8001", "phone", counts)
    send(_jpeg("red"), datetime.now(timezone.utc) - timedelta(minutes=2))
    assert counts == {"stale": 1} and calls == []
