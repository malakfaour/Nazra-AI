"""Day 3: benchmark candidate VLMs on your test images, in English and Arabic.

1. Put ~10 images in backend/test_images/ (sign, door, product label, street scene, some Arabic text).
2. From /backend with the venv active (models download from Hugging Face on first use, no login needed):
       python test_vlm.py            (uses VLM_MODEL, default Qwen/Qwen3-VL-2B-Instruct)
   Add --quant none to test fp16 instead of 4-bit.
Output: a table in the terminal + results/vlm_results_<date>-<time>.csv (a new file per run, so earlier
runs and your ratings are never overwritten). Open it and rate each answer 0/1/2 by hand.
"""
import argparse
import asyncio
import csv
import time
from datetime import datetime
from pathlib import Path

from app import safety
from app.config import settings
from app.gpu import VramPeak, vram_used_mb
from app import vlm
from app.vlm import ask_vlm, unload

QUESTIONS = [
    ("en", "What is in front of me?"),
    ("en", "What does the sign say?"),
    ("ar", "ماذا يوجد أمامي؟"),
    ("ar", "ماذا مكتوب على اللافتة؟"),
]


async def bench(model: str, images: list[Path], rows: list[dict]):
    baseline = vram_used_mb()
    with VramPeak() as vp:
        t0 = time.time()
        await asyncio.to_thread(vlm.load, model)  # download (first run) + load onto the GPU
        load_s = time.time() - t0
        await ask_vlm("Say OK.", [images[0].read_bytes()], model=model)  # warm-up
        for img in images:
            data = img.read_bytes()
            for lang, q in QUESTIONS:
                prompt = f"Question: {q}\nAnswer in {safety.LANG_NAMES[lang]}."
                t0 = time.time()
                raw = await ask_vlm(prompt, [data], model=model)
                took = time.time() - t0
                problem = safety.problem(raw, lang) or ""  # "banned", "script", "empty" or ""
                print(f"[{model}] {img.name} | {lang} | {took:.1f}s | problem={problem or '-'}\n    Q: {q}\n    A: {raw}\n")
                rows.append(dict(model=model, quant=settings.vlm_quant, image=img.name, lang=lang,
                                 question=q, seconds=round(took, 2), problem=problem,
                                 blocked=bool(problem), answer=raw, rating=""))
    for r in rows:
        if r["model"] == model:
            r["peak_vram_mb"] = vp.peak
    print(f"== {model}: load {load_s:.1f}s | peak VRAM {vp.peak} MiB (+{vp.peak - baseline} over baseline)\n")
    unload()
    await asyncio.sleep(3)


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", default=[settings.vlm_model])
    ap.add_argument("--images", default=str(settings.test_images_dir))
    ap.add_argument("--quant", choices=["4bit", "none"], default=None)
    args = ap.parse_args()
    if args.quant:
        settings.vlm_quant = args.quant

    exts = {".jpg", ".jpeg", ".png", ".webp"}
    images = sorted(p for p in Path(args.images).glob("*") if p.suffix.lower() in exts)
    if not images:
        raise SystemExit(f"No images found in {args.images}. Add some first (see the docstring).")
    print(f"{len(images)} images, {len(QUESTIONS)} questions each, quant={settings.vlm_quant}\n")

    rows: list[dict] = []
    for m in args.models:
        await bench(m, images, rows)

    Path("results").mkdir(exist_ok=True)
    out = Path("results") / f"vlm_results_{datetime.now():%Y%m%d-%H%M%S}.csv"
    with open(out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    print("SUMMARY: model | avg seconds per answer | answers blocked (of total) | peak VRAM")
    for m in args.models:
        mine = [r for r in rows if r["model"] == m]
        avg = sum(r["seconds"] for r in mine) / len(mine)
        blocked = sum(r["blocked"] for r in mine)
        print(f"{m} | {avg:.1f}s | {blocked}/{len(mine)} | {mine[0]['peak_vram_mb']} MiB")
    print(f"\nSaved {out} - rate answers in the 'rating' column (0 wrong, 1 partly, 2 good).")


if __name__ == "__main__":
    asyncio.run(main())
