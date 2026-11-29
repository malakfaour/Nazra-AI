import io
from datetime import datetime

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

import api


class FakeAnalyzer:
    def ocr(self, img):
        return "DO NOT ENTER"

    def embed_and_label(self, img):
        return np.zeros(512, np.float32), ["door"]


class FakeStore:
    def __init__(self):
        self.rows = {}

    def insert(self, device_id, captured_at, image_path, thumb_path, sharpness, ocr_text, objects, embedding):
        i = len(self.rows) + 1
        self.rows[i] = {"id": i, "captured_at": captured_at, "image_path": image_path,
                        "thumb_path": thumb_path, "ocr_text": ocr_text, "objects": objects}
        return i

    def get(self, frame_id):
        return self.rows.get(frame_id)

    def list(self, start, end, limit):
        rows = sorted(self.rows.values(), key=lambda r: r["captured_at"], reverse=True)
        return [r for r in rows if (not start or r["captured_at"] >= start) and (not end or r["captured_at"] <= end)][:limit]


def _scene(text, seed):
    rng = np.random.default_rng(seed)
    img = np.full((720, 960, 3), 240, np.uint8)
    for _ in range(12):
        x, y = int(rng.integers(0, 760)), int(rng.integers(0, 520))
        c = tuple(int(v) for v in rng.integers(0, 200, 3))
        cv2.rectangle(img, (x, y), (x + int(rng.integers(40, 200)), y + int(rng.integers(40, 200))), c, -1)
    cv2.putText(img, text, (60, 360), cv2.FONT_HERSHEY_SIMPLEX, 3, (0, 0, 0), 6)
    return img


def _jpeg(a):
    buf = io.BytesIO()
    Image.fromarray(cv2.cvtColor(a, cv2.COLOR_BGR2RGB)).save(buf, "JPEG")
    return buf.getvalue()


def _client(tmp_path):
    store = FakeStore()
    return TestClient(api.create_app(FakeAnalyzer(), store, tmp_path)), store


def _post(c, data, ts="2026-11-06T16:00:00Z", device="phone"):
    return c.post("/ingest/frame", files={"image": ("f.jpg", data, "image/jpeg")},
                  data={"timestamp": ts, "device_id": device})


def test_sharp_frame_is_stored_and_served(tmp_path):
    c, store = _client(tmp_path)
    r = _post(c, _jpeg(_scene("EXIT", 1)))
    assert r.status_code == 200
    body = r.json()
    assert body == {"stored": True, "reason": "ok", "frame_id": 1, "ocr_text": "DO NOT ENTER", "objects": ["door"]}
    img = c.get("/frames/1/image")
    assert img.status_code == 200 and img.headers["content-type"] == "image/jpeg"
    assert c.get("/frames/1/image?thumb=1").status_code == 200


def test_blurry_frame_is_not_stored(tmp_path):
    c, store = _client(tmp_path)
    r = _post(c, _jpeg(cv2.GaussianBlur(_scene("EXIT", 1), (0, 0), 12)))
    assert r.json()["stored"] is False and r.json()["reason"] == "blurry"
    assert store.rows == {}


def test_duplicate_is_not_stored_but_other_device_is(tmp_path):
    c, store = _client(tmp_path)
    data = _jpeg(_scene("EXIT", 1))
    assert _post(c, data).json()["stored"] is True
    assert _post(c, data).json()["reason"] == "duplicate"
    assert _post(c, data, device="tablet").json()["stored"] is True


def test_bad_image_and_bad_timestamp(tmp_path):
    c, _ = _client(tmp_path)
    assert _post(c, b"not an image").status_code == 400
    assert _post(c, _jpeg(_scene("EXIT", 1)), ts="yesterday").status_code == 422


def test_busy_service_skips_instead_of_queueing(tmp_path):
    c, _ = _client(tmp_path)

    class Slow(FakeAnalyzer):
        def ocr(self, img):
            r = _post(c, _jpeg(_scene("DOOR", 2)))  # a second frame arrives while this one is processing
            assert r.json() == {"stored": False, "reason": "busy", "frame_id": None, "ocr_text": "", "objects": []}
            return "x"

    c2 = TestClient(api.create_app(Slow(), FakeStore(), tmp_path))
    c = c2
    assert _post(c2, _jpeg(_scene("EXIT", 1))).json()["stored"] is True


def test_missing_frame_is_404_and_list_filters_by_time(tmp_path):
    c, _ = _client(tmp_path)
    assert c.get("/frames/99/image").status_code == 404
    _post(c, _jpeg(_scene("A", 1)), ts="2026-11-06T10:00:00Z")
    _post(c, _jpeg(_scene("B", 2)), ts="2026-11-06T12:00:00Z")
    all_ = c.get("/frames").json()["frames"]
    assert [f["id"] for f in all_] == [2, 1]
    later = c.get("/frames", params={"start": "2026-11-06T11:00:00Z"}).json()["frames"]
    assert [f["id"] for f in later] == [2]
    assert later[0]["image_url"] == "/frames/2/image" and datetime.fromisoformat(later[0]["timestamp"])
    assert c.get("/health").json() == {"status": "ok"}


def test_cors_lets_the_dashboard_read_frames(tmp_path):
    from fastapi.testclient import TestClient
    import api

    class _S:
        def list(self, *a):
            return []

    client = TestClient(api.create_app(object(), _S(), tmp_path / "nazra-cors"))
    r = client.get("/frames", headers={"Origin": "http://localhost:3000"})
    assert r.status_code == 200 and r.headers["access-control-allow-origin"] == "*"


def test_failed_database_insert_does_not_suppress_retry(tmp_path):
    class FlakyStore(FakeStore):
        fail = True
        def insert(self, *args):
            if self.fail:
                self.fail = False
                raise RuntimeError("database unavailable")
            return super().insert(*args)

    store = FlakyStore()
    client = TestClient(api.create_app(FakeAnalyzer(), store, tmp_path))
    data = _jpeg(_scene("LAPTOP", 7))
    with pytest.raises(RuntimeError, match="database unavailable"):
        _post(client, data)
    assert _post(client, data).json()["stored"] is True
    assert len(store.rows) == 1


def test_out_of_order_capture_times_are_listed_by_capture_not_arrival(tmp_path):
    client, _ = _client(tmp_path)
    assert _post(client, _jpeg(_scene("BED", 1)), ts="2026-11-06T12:00:00Z").json()["stored"]
    assert _post(client, _jpeg(_scene("LAPTOP", 2)), ts="2026-11-06T11:59:00Z").json()["stored"]
    assert [f["id"] for f in client.get("/frames").json()["frames"]] == [1, 2]


def test_stored_observation_is_searchable_immediately(tmp_path):
    class SearchableAnalyzer(FakeAnalyzer):
        def embed_text(self, text):
            return np.zeros(512, np.float32)

    class SearchableStore(FakeStore):
        def candidates(self, embedding, start, end, limit):
            return self.recent_candidates(embedding, start, end, limit)

        def recent_candidates(self, embedding, start, end, limit):
            return [
                {**row, "sim": 0.2}
                for row in self.list(start, end, limit)
            ]

    client = TestClient(api.create_app(SearchableAnalyzer(), SearchableStore(), tmp_path))
    captured = "2026-11-06T16:00:00Z"
    stored = _post(client, _jpeg(_scene("DOOR", 4)), ts=captured).json()
    found = client.post("/search", json={"text": "door", "order": "relevant_recent",
                                          "start": "2026-11-06T15:59:00Z",
                                          "end": "2026-11-06T16:01:00Z"}).json()["frames"]
    assert stored["stored"] is True
    assert [frame["id"] for frame in found] == [stored["frame_id"]]
    assert found[0]["timestamp"] == "2026-11-06T16:00:00+00:00"
