"""Speed and search evaluation (Rana): the numbers for the "Test results" deliverable.

    python evaluate.py                       # images in samples/, questions in eval/questions.csv
    python evaluate.py --images samples --questions eval/questions.csv --api http://localhost:8001

What it does (the API must be running):
  1. Posts every image in --images to /ingest/frame, one at a time, timing each one (speed per ingested frame).
  2. Asks every question of POST /search, timing each one, and checks whether the expected image came back.
  3. Writes results/search_<date>-<time>.csv (open it in Excel) and a short .txt summary, and prints the summary.

questions.csv columns (UTF-8):
  question        what the user would ask, in any language
  language        en / ar / fr (just a label for your report)
  search_text     what Malak's pipeline would send to /search (English; for an Arabic question, its translation).
                  Leave empty to use the question as is.
  expected_image  file name of the image that should come back first, e.g. door.jpg. If several images
                  are acceptable, separate them with | (e.g. door.jpg|gate.jpg).
                  Leave EMPTY for a question nothing in the images answers: the right behaviour is a score
                  under SEARCH_MIN_SCORE, so the assistant says "I'm not sure".

Only frames ingested by this run are searched (a time filter), so old test frames do not interfere.
"""
import argparse
import csv
import json
import math
import os
import statistics
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp"}


def load_questions(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    out = []
    for r in rows:
        q = (r.get("question") or "").strip()
        if q:
            out.append({"question": q, "language": (r.get("language") or "").strip(),
                        "search_text": (r.get("search_text") or "").strip() or q,
                        "expected_image": (r.get("expected_image") or "").strip()})
    return out


def ingest_images(client: httpx.Client, images_dir: Path) -> tuple[dict[int, str], list[dict]]:
    """Post each image as its own device, with a device id that is new on every run, so the server's
    duplicate filter (which remembers recent frames per device) never rejects an image as a repeat."""
    frame_to_image, timings = {}, []
    run_id = datetime.now().strftime("%H%M%S")
    for p in sorted(images_dir.iterdir()):
        if p.suffix.lower() not in IMAGE_EXT:
            continue
        t0 = time.perf_counter()
        r = client.post("/ingest/frame", files={"image": (p.name, p.read_bytes(), "image/jpeg")},
                        data={"device_id": f"eval-{run_id}-{p.stem}", "timestamp": datetime.now(timezone.utc).isoformat()})
        r.raise_for_status()
        body = r.json()
        timings.append({"image": p.name, "stored": body["stored"], "reason": body["reason"],
                        "seconds": round(time.perf_counter() - t0, 2)})
        if body["stored"]:
            frame_to_image[body["frame_id"]] = p.name
    return frame_to_image, timings


def run_questions(client: httpx.Client, questions: list[dict], frame_to_image: dict[int, str],
                  start_iso: str, k: int, min_score: float) -> list[dict]:
    rows = []
    for q in questions:
        t0 = time.perf_counter()
        body = {"text": q["search_text"], "start": start_iso, "k": k}
        if q["question"] != q["search_text"]:
            body["text_original"] = q["question"]      # like Malak's /ask: the question as spoken
        r = client.post("/search", json=body)
        r.raise_for_status()
        ms = round((time.perf_counter() - t0) * 1000)
        frames = r.json()["frames"]
        names = [frame_to_image.get(f["id"], f"frame {f['id']}") for f in frames]
        top_score = frames[0]["score"] if frames else 0.0
        passes = top_score >= min_score  # below this the assistant says "I'm not sure" without calling the VLM
        exp = {e.strip() for e in q["expected_image"].split("|") if e.strip()}  # one or several acceptable images
        if exp:
            ok1 = passes and names[:1] != [] and names[0] in exp
            ok3 = any(n in exp and f["score"] >= min_score for n, f in zip(names, frames))
        else:  # nothing should match: the right behaviour is "I'm not sure"
            ok1 = ok3 = not passes
        rows.append({**q, "top1_image": names[0] if names else "", "top1_score": top_score,
                     "top_images": " | ".join(names), "passes_threshold": passes,
                     "correct_at_1": ok1, "correct_at_3": ok3, "search_ms": ms})
    return rows


def summarize(timings: list[dict], rows: list[dict], min_score: float) -> dict:
    def pct(n, d):
        return round(100 * n / d, 1) if d else None

    stored = [t["seconds"] for t in timings if t["stored"]]
    ms = sorted(r["search_ms"] for r in rows)
    pos = [r for r in rows if r["expected_image"]]
    neg = [r for r in rows if not r["expected_image"]]
    return {
        "images": len(timings), "stored": len(stored),
        "not_stored": {t["image"]: t["reason"] for t in timings if not t["stored"]},
        "ingest_avg_s": round(statistics.mean(stored), 2) if stored else None,
        "ingest_max_s": max(stored) if stored else None,
        "questions": len(rows), "search_min_score": min_score,
        "search_avg_ms": round(statistics.mean(ms)) if ms else None,
        "search_p95_ms": ms[max(0, math.ceil(0.95 * len(ms)) - 1)] if ms else None,
        "top1_pct": pct(sum(r["correct_at_1"] for r in pos), len(pos)),
        "top3_pct": pct(sum(r["correct_at_3"] for r in pos), len(pos)),
        "im_not_sure_ok_pct": pct(sum(r["correct_at_1"] for r in neg), len(neg)),
    }


def format_summary(s: dict) -> str:
    lines = [
        "SPEED",
        f"  images posted: {s['images']}, stored: {s['stored']}"
        + (f", not stored: {s['not_stored']}" if s["not_stored"] else ""),
        f"  time per stored frame (filter + OCR + CLIP + DB): avg {s['ingest_avg_s']} s, max {s['ingest_max_s']} s",
        f"  /search: avg {s['search_avg_ms']} ms, 95th percentile {s['search_p95_ms']} ms",
        "SEARCH QUALITY",
        f"  questions: {s['questions']} (score threshold {s['search_min_score']})",
        f"  right image first: {s['top1_pct']} %    right image in top 3: {s['top3_pct']} %",
        f"  questions with no answer correctly below the threshold (\"I'm not sure\"): {s['im_not_sure_ok_pct']} %",
    ]
    return "\n".join(lines)


def main(argv=None) -> int:
    load_dotenv(ROOT / ".env")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--images", type=Path, default=Path("samples"))
    ap.add_argument("--questions", type=Path, default=Path("eval/questions.csv"))
    ap.add_argument("--api", default=f"http://localhost:{os.getenv('VISION_PORT', '8001')}")
    ap.add_argument("--k", type=int, default=3)
    ap.add_argument("--out", type=Path, default=Path("results"))
    args = ap.parse_args(argv)
    min_score = float(os.getenv("SEARCH_MIN_SCORE", "0.25"))

    questions = load_questions(args.questions)
    if not questions:
        print(f"No questions found in {args.questions}", file=sys.stderr)
        return 1
    start = (datetime.now(timezone.utc) - timedelta(seconds=2)).isoformat()
    with httpx.Client(base_url=args.api, timeout=300) as client:
        print(f"Ingesting images from {args.images} ...")
        frame_to_image, timings = ingest_images(client, args.images)
        for t in timings:
            print(f"  {t['image']}: {'stored' if t['stored'] else t['reason']} in {t['seconds']} s")
        print(f"Asking {len(questions)} questions ...")
        rows = run_questions(client, questions, frame_to_image, start, args.k, min_score)

    summary = summarize(timings, rows, min_score)
    args.out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    csv_path = args.out / f"search_{stamp}.csv"
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:  # BOM so Excel shows Arabic correctly
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    (args.out / f"search_{stamp}.summary.txt").write_text(format_summary(summary) + "\n", encoding="utf-8")
    (args.out / f"search_{stamp}.ingest.json").write_text(json.dumps(timings, indent=2), encoding="utf-8")
    print("\n" + format_summary(summary))
    print(f"\nSaved {csv_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
