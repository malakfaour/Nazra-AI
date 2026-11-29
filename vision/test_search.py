from datetime import datetime, timezone

import numpy as np
import pytest
from fastapi.testclient import TestClient

import api
from search import clip_score, rank, text_score


def _t(h):
    return datetime(2026, 11, 6, h, 0, tzinfo=timezone.utc)


def test_text_score_tolerates_ocr_slips_and_uses_object_labels():
    assert text_score("do not enter", "D0 NOT ٤NTER", []) == 1.0
    assert text_score("what is written on the door", "", ["door"]) == 1.0
    assert text_score("exit sign", "DO NOT ENTER", ["door"]) == 0.0
    assert text_score("what is in front of me", "EXIT", []) == 0.0  # only stop words


def test_clip_score_is_rescaled_and_clamped():
    assert clip_score(0.10) == 0.0
    assert clip_score(0.24) == pytest.approx(0.5, abs=0.01)
    assert clip_score(0.40) == 1.0


def test_rank_orders_by_score_then_recency():
    cands = [
        {"id": 1, "captured_at": _t(9), "sim": 0.20, "ocr_text": "", "objects": []},
        {"id": 2, "captured_at": _t(10), "sim": 0.20, "ocr_text": "PHARMACY", "objects": []},
        {"id": 3, "captured_at": _t(11), "sim": 0.20, "ocr_text": "", "objects": []},
    ]
    ranked = rank(cands, "pharmacy")
    assert [c["id"] for c in ranked] == [2, 3, 1]
    assert all(0 <= c["score"] <= 1 for c in ranked)
    assert ranked[0]["score"] > ranked[1]["score"]
    assert ranked[1]["score"] == ranked[2]["score"]


def test_exact_text_match_beats_a_strong_visual_only_match():
    cands = [
        {"id": 1, "captured_at": _t(9), "sim": 0.20, "ocr_text": "PHARMACY", "objects": []},
        {"id": 2, "captured_at": _t(10), "sim": 0.40, "ocr_text": "", "objects": []},
    ]
    ranked = rank(cands, "pharmacy")
    assert ranked[0]["id"] == 1 and ranked[0]["score"] > 0.85 and ranked[1]["score"] == 0.7


class _Analyzer:
    def embed_text(self, text):
        return np.zeros(512, np.float32)


class _Store:
    def __init__(self):
        self.rows = [
            {"id": 1, "captured_at": _t(9), "image_path": "", "thumb_path": "", "ocr_text": "EXIT", "objects": ["sign"], "sim": 0.20},
            {"id": 2, "captured_at": _t(10), "image_path": "", "thumb_path": "", "ocr_text": "PHARMACY", "objects": ["sign"], "sim": 0.20},
            {"id": 3, "captured_at": _t(11), "image_path": "", "thumb_path": "", "ocr_text": "", "objects": ["door"], "sim": 0.35},
        ]

    def candidates(self, emb, start, end, limit):
        return [r for r in self.rows if (not start or r["captured_at"] >= start) and (not end or r["captured_at"] <= end)]

    def recent_candidates(self, emb, start, end, limit):
        return sorted(self.candidates(emb, start, end, limit), key=lambda r: r["captured_at"], reverse=True)[:limit]

    def list(self, start, end, limit):
        rows = sorted(self.candidates(None, start, end, limit), key=lambda r: r["captured_at"], reverse=True)
        return rows[:limit]


def _client(tmp_path):
    return TestClient(api.create_app(_Analyzer(), _Store(), tmp_path))


def test_search_returns_contract_shape_best_first(tmp_path):
    r = _client(tmp_path).post("/search", json={"text": "pharmacy sign", "k": 2})
    assert r.status_code == 200
    frames = r.json()["frames"]
    assert [f["id"] for f in frames] == [2, 3]
    assert set(frames[0]) == {"id", "timestamp", "score", "ocr_text", "objects", "image_url"}
    assert frames[0]["image_url"] == "/frames/2/image"
    assert frames[0]["score"] > frames[1]["score"]


def test_search_respects_time_range(tmp_path):
    r = _client(tmp_path).post("/search", json={"text": "pharmacy", "start": "2026-11-06T10:30:00Z", "k": 5})
    assert [f["id"] for f in r.json()["frames"]] == [3]


def test_blank_text_or_recent_order_returns_newest_frames(tmp_path):
    c = _client(tmp_path)
    for body in ({"text": "", "k": 2}, {"text": "what is in front of me", "order": "recent", "k": 2}):
        frames = c.post("/search", json=body).json()["frames"]
        assert [f["id"] for f in frames] == [3, 2]
        assert all(f["score"] == 1.0 for f in frames)


def test_search_validates_k(tmp_path):
    assert _client(tmp_path).post("/search", json={"text": "x", "k": 0}).status_code == 422


def test_relevant_recent_prioritizes_newer_verified_candidates(tmp_path):
    store = _Store()
    store.rows = [
        {"id": 1, "captured_at": _t(9), "ocr_text": "", "objects": ["laptop"], "sim": 0.40},
        {"id": 2, "captured_at": _t(10), "ocr_text": "", "objects": ["laptop"], "sim": 0.24},
        {"id": 3, "captured_at": _t(11), "ocr_text": "", "objects": ["bed"], "sim": 0.10},
    ]
    client = TestClient(api.create_app(_Analyzer(), store, tmp_path))
    frames = client.post("/search", json={"text": "laptop", "order": "relevant_recent", "k": 3}).json()["frames"]
    assert [f["id"] for f in frames] == [2, 1]


def test_relevant_recent_retains_unlabelled_visual_candidate_for_verification(tmp_path):
    store = _Store()
    store.rows = [
        {"id": 4, "captured_at": _t(11), "ocr_text": "", "objects": [], "sim": 0.23},
    ]
    client = TestClient(api.create_app(_Analyzer(), store, tmp_path))
    frames = client.post("/search", json={"text": "laptop", "order": "relevant_recent"}).json()["frames"]
    assert [frame["id"] for frame in frames] == [4]


def test_database_row_keeps_capture_and_save_times_separate():
    from store import _row

    captured = _t(10)
    saved = _t(11)
    row = _row((7, captured, "frame.jpg", "thumb.jpg", "", ["laptop"], saved))
    assert row["captured_at"] == captured
    assert row["ingested_at"] == saved


PAGE = ("After birth young mammals need their parents to take care of them Birds take care of their young "
        "once they hatch out They prepare their nests and keep them warm Insects lay their eggs in environments "
        "suitable for their larvae IMPORTANT WORDS Umbilical cord Incubation Hatching Metamorphosis Larva "
        "Cocoon Molting Chrysalis read")


def test_short_query_words_do_not_fuzzy_match_a_page_full_of_text():
    # "car" ~ "care" and "red" ~ "read" used to make "a red sports car" score 0.6 on a textbook page
    assert text_score("is there a red sports car", PAGE, []) == 0.0
    assert text_score("take care of young", PAGE, []) == 1.0  # exact words still match
    assert text_score("hatching", PAGE, []) == 1.0


def test_short_text_keeps_fuzzy_matching_for_short_words():
    assert text_score("where is the exit", "EXT", []) == 1.0   # live test: the sign was read as EXT
    assert text_score("door", "DOORS", []) == 1.0              # a 4-letter word still matches a slip on a sign
    assert text_score("door", PAGE + " doors", []) == 0.0     # ...but not on a page full of text


AR_PAGE = "قصة عن شجرة الكرز في الحديقة. كانت الشجرة كبيرة وجميلة"


def test_arabic_question_matches_arabic_ocr_text():
    # spelling variants and the "al" prefix must not matter
    assert text_score("ما هي القصة عن شجرة الكرز؟", AR_PAGE, []) == 1.0
    assert text_score("قصه عن شجره الكرز", AR_PAGE, []) == 1.0
    assert text_score("ماذا يوجد في الحديقة", "الحَديقَة", []) == 1.0


def test_text_original_is_matched_against_ocr_and_is_optional():
    cand = {"id": 1, "sim": 0.1, "ocr_text": AR_PAGE, "objects": [], "captured_at": _t(1)}
    q = "what is the story about the cherry tree"
    base = rank([cand], q)[0]["score"]
    assert rank([cand], q, None)[0]["score"] == base
    assert rank([cand], q, q)[0]["score"] == base
    assert rank([cand], q, "")[0]["score"] == base
    assert rank([cand], q, "ما هي القصة عن شجرة الكرز؟")[0]["score"] > base + 0.4

