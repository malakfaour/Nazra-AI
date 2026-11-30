"""Faces are blurred before a frame is analysed or written to disk; fail closed without the model."""
import io

import numpy as np
from fastapi.testclient import TestClient
from PIL import Image

import api
import face_blur
from test_ingest_api import FakeAnalyzer, FakeStore

FACE = (60, 60, 80, 80)


def noisy(size=(320, 240), seed=3) -> Image.Image:
    rng = np.random.default_rng(seed)
    return Image.fromarray(rng.integers(0, 255, (size[1], size[0], 3), dtype=np.uint8))


def detail(img: Image.Image, box) -> float:
    x, y, w, h = box
    return float(np.asarray(img.convert("L").crop((x, y, x + w, y + h)), dtype=float).std())


def post(client, img):
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=95)
    return client.post("/ingest/frame", files={"image": ("f.jpg", buf.getvalue(), "image/jpeg")},
                       data={"timestamp": "2026-11-30T16:00:00Z", "device_id": "phone"})


def test_stored_frame_has_the_face_blurred(tmp_path, monkeypatch):
    monkeypatch.setattr(face_blur, "find_faces", lambda img: [FACE])
    store = FakeStore()
    client = TestClient(api.create_app(FakeAnalyzer(), store, tmp_path))
    original = noisy()
    r = post(client, original).json()
    assert r["stored"] is True
    saved = Image.open(io.BytesIO(client.get(f"/frames/{r['frame_id']}/image").content))
    assert detail(saved, FACE) < detail(original, FACE) * 0.5  # what is on disk is blurred


def test_frame_is_dropped_without_the_face_model(tmp_path, monkeypatch):
    monkeypatch.setattr(face_blur, "MODEL_PATH", tmp_path / "missing.onnx")
    store = FakeStore()
    client = TestClient(api.create_app(FakeAnalyzer(), store, tmp_path))
    r = post(client, noisy()).json()
    assert r == {"stored": False, "reason": "privacy", "frame_id": None, "ocr_text": "", "objects": []}
    assert not list(tmp_path.rglob("*.jpg"))  # nothing written
