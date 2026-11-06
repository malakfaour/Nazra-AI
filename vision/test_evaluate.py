import csv

import cv2
import numpy as np
from fastapi.testclient import TestClient

import api
import evaluate
from search import clip_score  # noqa: F401  (makes sure search is importable alongside)


class FakeAnalyzer:
    TEXT = {(960, 720): "DO NOT ENTER", (800, 600): "PHARMACY"}

    def ocr(self, img):
        return self.TEXT[img.size]

    def embed_and_label(self, img):
        return np.zeros(512, np.float32), []

    def embed_text(self, text):
        return np.zeros(512, np.float32)


class FakeStore:
    def __init__(self):
        self.rows = {}

    def insert(self, device_id, captured_at, image_path, thumb_path, sharpness, ocr_text, objects, embedding):
        i = len(self.rows) + 1
        self.rows[i] = {"id": i, "captured_at": captured_at, "image_path": image_path,
                        "thumb_path": thumb_path, "ocr_text": ocr_text, "objects": objects}
        return i

    def list(self, start, end, limit):
        rows = [r for r in self.rows.values() if not start or r["captured_at"] >= start]
        return sorted(rows, key=lambda r: r["captured_at"], reverse=True)[:limit]

    def candidates(self, emb, start, end, limit):
        return [{**r, "sim": 0.2} for r in self.list(start, end, limit)]


def _write_image(path, size, seed):
    rng = np.random.default_rng(seed)
    img = np.full((size[1], size[0], 3), 240, np.uint8)
    for _ in range(12):
        x, y = int(rng.integers(0, size[0] - 200)), int(rng.integers(0, size[1] - 200))
        c = tuple(int(v) for v in rng.integers(0, 200, 3))
        cv2.rectangle(img, (x, y), (x + int(rng.integers(40, 200)), y + int(rng.integers(40, 200))), c, -1)
    cv2.putText(img, "X", (60, 360), cv2.FONT_HERSHEY_SIMPLEX, 3, (0, 0, 0), 6)
    cv2.imwrite(str(path), img)


def _questions(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["question", "language", "search_text", "expected_image"])
        w.writerows(rows)


def test_load_questions_defaults_search_text_and_skips_blank_rows(tmp_path):
    p = tmp_path / "q.csv"
    _questions(p, [["Where is the exit?", "en", "", "exit.jpg"], ["ما المكتوب؟", "ar", "what is written", ""], ["", "", "", ""]])
    qs = evaluate.load_questions(p)
    assert [q["search_text"] for q in qs] == ["Where is the exit?", "what is written"]
    assert qs[1]["expected_image"] == "" and qs[1]["question"] == "ما المكتوب؟"


def test_full_run_measures_accuracy_and_im_not_sure(tmp_path):
    images = tmp_path / "img"
    images.mkdir()
    _write_image(images / "door.jpg", (960, 720), 1)
    _write_image(images / "pharm.jpg", (800, 600), 2)
    qfile = tmp_path / "q.csv"
    _questions(qfile, [
        ["do not enter", "en", "", "door.jpg"],
        ["pharmacy", "en", "", "pharm.jpg"],
        ["pharmacy again", "en", "pharmacy", "door.jpg"],  # deliberately wrong expectation
        ["banana split", "en", "", ""],                      # nothing matches: should be "not sure"
        ["pharmacy or door", "en", "pharmacy", "door.jpg|pharm.jpg"],  # either image is acceptable
    ])
    client = TestClient(api.create_app(FakeAnalyzer(), FakeStore(), tmp_path / "frames"), base_url="http://test")

    from datetime import datetime, timedelta, timezone
    start = (datetime.now(timezone.utc) - timedelta(seconds=2)).isoformat()
    frame_to_image, timings = evaluate.ingest_images(client, images)
    assert sorted(frame_to_image.values()) == ["door.jpg", "pharm.jpg"] and all(t["stored"] for t in timings)

    rows = evaluate.run_questions(client, evaluate.load_questions(qfile), frame_to_image, start, 3, 0.25)
    assert [r["correct_at_1"] for r in rows] == [True, True, False, True, True]
    assert rows[0]["top1_image"] == "door.jpg" and rows[3]["passes_threshold"] is False

    s = evaluate.summarize(timings, rows, 0.25)
    assert s["stored"] == 2 and s["questions"] == 5
    assert s["top1_pct"] == 75.0 and s["top3_pct"] == 75.0 and s["im_not_sure_ok_pct"] == 100.0
    assert "right image first: 75.0 %" in evaluate.format_summary(s)


def test_summarize_percentiles_and_unstored_images():
    timings = [{"image": "a.jpg", "stored": True, "reason": "ok", "seconds": 8.0},
               {"image": "b.jpg", "stored": False, "reason": "blurry", "seconds": 0.1}]
    rows = [{"expected_image": "a.jpg", "correct_at_1": True, "correct_at_3": True, "search_ms": ms}
            for ms in range(100, 2100, 100)]
    s = evaluate.summarize(timings, rows, 0.25)
    assert s["not_stored"] == {"b.jpg": "blurry"} and s["ingest_avg_s"] == 8.0
    assert s["search_p95_ms"] == 1900 and s["im_not_sure_ok_pct"] is None
