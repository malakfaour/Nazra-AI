"""Week-1 check (Rana): store one image with OCR text, object labels and a CLIP embedding, then search it.

Run from /vision with the venv active and Postgres up:
    python week1_test.py samples/test1.jpg "a sign with text"
First run downloads the EasyOCR (EN+AR) and CLIP models, so it takes a few minutes.
"""
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import open_clip
import psycopg
import torch
import easyocr
from dotenv import load_dotenv
from pgvector.psycopg import register_vector
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
sys.stdout.reconfigure(encoding="utf-8")

MAX_SIDE = int(os.getenv("FRAME_JPEG_MAX_SIDE", "960"))
STORAGE = (ROOT / os.getenv("FRAME_STORAGE_DIR", "./data/frames")).resolve()
LABELS = ["door", "stairs", "sign", "person", "car", "table", "chair", "window",
          "elevator", "bottle", "product label", "street"]


def connect():
    return psycopg.connect(
        host=os.getenv("POSTGRES_HOST", "localhost"),
        port=os.getenv("POSTGRES_PORT", "5432"),
        dbname=os.getenv("POSTGRES_DB", "worlddescriber"),
        user=os.getenv("POSTGRES_USER", "wd"),
        password=os.getenv("POSTGRES_PASSWORD", "change_me"),
        autocommit=True,
    )


def main(image_file: str, query: str):
    t0 = time.time()
    img = ImageOps.exif_transpose(Image.open(image_file)).convert("RGB")
    img.thumbnail((MAX_SIDE, MAX_SIDE))

    STORAGE.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    path = STORAGE / f"{stamp}.jpg"
    thumb_path = STORAGE / f"{stamp}_thumb.jpg"
    img.save(path, "JPEG", quality=85)
    thumb = img.copy()
    thumb.thumbnail((240, 240))
    thumb.save(thumb_path, "JPEG", quality=80)

    print("Reading text (EasyOCR, EN + AR)...")
    arr = np.array(img)
    # English from an English-only reader (the mixed reader confuses Latin letters with Arabic look-alikes);
    # Arabic words only from the Arabic reader, keeping tokens with 2+ real Arabic letters.
    en_text = " ".join(easyocr.Reader(["en"], gpu=False).readtext(arr, detail=0, paragraph=False))
    ar_all = " ".join(easyocr.Reader(["ar", "en"], gpu=False).readtext(arr, detail=0, paragraph=False))
    ar_words = [w for w in ar_all.split() if len(re.findall(r"[\u0621-\u064A]", w)) >= 2]
    ocr_text = " ".join([en_text] + ar_words).strip()
    print("OCR text:", ocr_text or "(none)")

    print("Loading CLIP...")
    model, _, preprocess = open_clip.create_model_and_transforms("ViT-B-32", pretrained="laion2b_s34b_b79k")
    model.eval()
    tok = open_clip.get_tokenizer("ViT-B-32")
    with torch.no_grad():
        f = model.encode_image(preprocess(img).unsqueeze(0))
        f /= f.norm(dim=-1, keepdim=True)
        t = model.encode_text(tok([f"a photo of a {l}" for l in LABELS]))
        t /= t.norm(dim=-1, keepdim=True)
        probs = (100 * f @ t.T).softmax(dim=-1)[0]
        q = model.encode_text(tok([query]))
        q /= q.norm(dim=-1, keepdim=True)
    objects = [LABELS[i] for i in probs.argsort(descending=True)[:3].tolist() if probs[i] > 0.15]
    print("Objects:", objects)
    emb = f[0].numpy().astype(np.float32)
    qemb = q[0].numpy().astype(np.float32)
    sharp = float(__import__("cv2").Laplacian(np.array(img.convert("L")), 5).var())

    with connect() as conn:
        conn.execute((Path(__file__).parent / "schema.sql").read_text())
        register_vector(conn)
        row = conn.execute(
            "INSERT INTO frames (image_path, thumb_path, sharpness, ocr_text, objects, embedding) "
            "VALUES (%s,%s,%s,%s,%s,%s) RETURNING id",
            (str(path), str(thumb_path), sharp, ocr_text, objects, emb),
        ).fetchone()
        print("Saved frame id", row[0])

        print(f"\nSearch: {query!r}")
        for r in conn.execute(
            "SELECT id, captured_at, ocr_text, objects, 1 - (embedding <=> %s) AS sim "
            "FROM frames ORDER BY embedding <=> %s LIMIT 3", (qemb, qemb)).fetchall():
            print(f"  id={r[0]} sim={r[4]:.3f} objects={r[3]} ocr={r[2][:60]!r}")
    print(f"Done in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "samples/test1.jpg",
         sys.argv[2] if len(sys.argv) > 2 else "a sign with text")
