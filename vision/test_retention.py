import time
from datetime import datetime, timedelta, timezone

from retention import purge, start_background

NOW = datetime(2026, 11, 6, 20, 0, tzinfo=timezone.utc)


class _StoreWithThumbs:
    def __init__(self, rows):
        self.rows = rows  # {id: {"ingested_at", "image_path", "thumb_path"}}

    def delete_older_than(self, cutoff):
        old = [i for i, r in self.rows.items() if r["ingested_at"] < cutoff]
        out = []
        for i in old:
            r = self.rows.pop(i)
            out.append((r["image_path"], r["thumb_path"]))
        return out



def _frame(root, name, age_h):
    img, thumb = root / f"{name}.jpg", root / f"{name}_thumb.jpg"
    img.write_bytes(b"x")
    thumb.write_bytes(b"x")
    return {"ingested_at": NOW - timedelta(hours=age_h), "image_path": str(img), "thumb_path": str(thumb)}


def test_old_frames_lose_rows_and_files_new_ones_stay(tmp_path):
    store = _StoreWithThumbs({1: _frame(tmp_path, "old", 5), 2: _frame(tmp_path, "new", 1)})
    assert purge(store, 4, tmp_path, now=NOW) == 1
    assert list(store.rows) == [2]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["new.jpg", "new_thumb.jpg"]


def test_exactly_at_the_limit_is_kept_and_just_over_is_deleted(tmp_path):
    store = _StoreWithThumbs({1: _frame(tmp_path, "edge", 4), 2: _frame(tmp_path, "over", 4.01)})
    assert purge(store, 4, tmp_path, now=NOW) == 1
    assert list(store.rows) == [1]


def test_missing_file_is_not_an_error(tmp_path):
    f = _frame(tmp_path, "gone", 9)
    (tmp_path / "gone.jpg").unlink()
    assert purge(_StoreWithThumbs({1: f}), 4, tmp_path, now=NOW) == 1
    assert not (tmp_path / "gone_thumb.jpg").exists()


def test_never_deletes_files_outside_the_frame_folder(tmp_path):
    frames, other = tmp_path / "frames", tmp_path / "other"
    frames.mkdir()
    other.mkdir()
    f = _frame(other, "precious", 9)
    assert purge(_StoreWithThumbs({1: f}), 4, frames, now=NOW) == 1  # row removed, files left alone
    assert (other / "precious.jpg").exists() and (other / "precious_thumb.jpg").exists()


def test_background_job_purges_and_survives_errors(tmp_path):
    calls = {"n": 0}

    class Flaky(_StoreWithThumbs):
        def delete_older_than(self, cutoff):
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("database blip")
            return super().delete_older_than(cutoff)

    store = Flaky({1: {**_frame(tmp_path, "old", 0), "ingested_at": datetime(2020, 1, 1, tzinfo=timezone.utc)}})
    stop = start_background(store, 4, tmp_path, interval_s=0.05)
    deadline = time.time() + 3
    while store.rows and time.time() < deadline:
        time.sleep(0.05)
    stop.set()
    assert not store.rows and calls["n"] >= 2
