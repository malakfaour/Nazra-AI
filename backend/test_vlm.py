"""Benchmark the vision-language model on your test images, in English and Arabic.

1. Put ~10 images in backend/test_images/ (sign, door, product label, street scene, some Arabic text).
2. From /backend with the venv active:
       python test_vlm.py                      (VLM_PROVIDER from .env, default gemini)
       python test_vlm.py --provider local     (Qwen/Qwen3-VL-2B-Instruct on the GPU, needs
                                                requirements-local.txt; add --quant none for fp16)
   Gemini needs GEMINI_API_KEY in .env. Calls are spaced out (--delay) to stay under free-tier limits.
Output: a table in the terminal + results/vlm_results_<date>-<time>.csv (a new file per run, so earlier
runs and your ratings are never overwritten). Open it and rate each answer 0/1/2 by hand.
"""
import argparse
import asyncio
import contextlib
import csv
import time
from datetime import datetime
from pathlib import Path

from app import safety, vlm
from app.config import settings
from app.vlm import VLMUnavailable, ask_vlm

QUESTIONS = [
    ("en", "What is in front of me?"),
    ("en", "What does the sign say?"),
    ("ar", "ماذا يوجد أمامي؟"),
    ("ar", "ماذا مكتوب على اللافتة؟"),
]


async def bench(model: str, images: list[Path], rows: list[dict], delay: float):
    local = settings.vlm_provider == "local"
    if local:
        from app.gpu import VramPeak

        peak_ctx = VramPeak()
    else:
        peak_ctx = contextlib.nullcontext()
    with peak_ctx as vp:
        t0 = time.time()
        if local:
            await asyncio.to_thread(vlm.load, model)  # download (first run) + load onto the GPU
        await ask_vlm("Say OK.", [images[0].read_bytes()], model=model)  # warm-up / key check
        load_s = time.time() - t0
        for img in images:
            data = img.read_bytes()
            for lang, q in QUESTIONS:
                await asyncio.sleep(delay)
                prompt = f"Question: {q}\nAnswer in {safety.LANG_NAMES[lang]}."
                t0 = time.time()
                try:
                    raw = await ask_vlm(prompt, [data], model=model)
                    problem = safety.problem(raw, lang) or ""  # "banned", "script", "empty" or ""
                except VLMUnavailable as e:
                    raw, problem = f"ERROR: {e}", "error"
                took = time.time() - t0
                print(f"[{model}] {img.name} | {lang} | {took:.1f}s | problem={problem or '-'}\n    Q: {q}\n    A: {raw}\n")
                rows.append(dict(provider=settings.vlm_provider, model=model,
                                 quant=settings.vlm_quant if local else "", image=img.name, lang=lang,
                                 question=q, seconds=round(took, 2), problem=problem,
                                 blocked=bool(problem), answer=raw, rating=""))
    peak = vp.peak if local else ""
    for r in rows:
        if r["model"] == model:
            r["peak_vram_mb"] = peak
    print(f"== {model}: first answer / load {load_s:.1f}s" + (f" | peak VRAM {peak} MiB" if local else "") + "\n")
    if local:
        vlm.unload()
        await asyncio.sleep(3)


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", choices=["gemini", "local"], default=None)
    ap.add_argument("--models", nargs="+", default=None)
    ap.add_argument("--images", default=str(settings.test_images_dir))
    ap.add_argument("--quant", choices=["4bit", "none"], default=None)
    ap.add_argument("--delay", type=float, default=None, help="seconds between calls (default 4.5 for gemini, 0 local)")
    args = ap.parse_args()
    if args.provider:
        settings.vlm_provider = args.provider
    if args.quant:
        settings.vlm_quant = args.quant
    local = settings.vlm_provider == "local"
    models = args.models or [settings.vlm_model if local else settings.gemini_model]
    delay = args.delay if args.delay is not None else (0.0 if local else 4.5)

    exts = {".jpg", ".jpeg", ".png", ".webp"}
    images = sorted(p for p in Path(args.images).glob("*") if p.suffix.lower() in exts)
    if not images:
        raise SystemExit(f"No images found in {args.images}. Add some first (see the docstring).")
    print(f"{len(images)} images, {len(QUESTIONS)} questions each, provider={settings.vlm_provider}\n")

    rows: list[dict] = []
    for m in models:
        try:
            await bench(m, images, rows, delay)
        except VLMUnavailable as e:
            raise SystemExit(f"{m}: {e}")

    Path("results").mkdir(exist_ok=True)
    out = Path("results") / f"vlm_results_{datetime.now():%Y%m%d-%H%M%S}.csv"
    with open(out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    print("SUMMARY: model | avg seconds per answer | answers blocked (of total) | peak VRAM")
    for m in models:
        mine = [r for r in rows if r["model"] == m]
        avg = sum(r["seconds"] for r in mine) / len(mine)
        blocked = sum(r["blocked"] for r in mine)
        vram = f"{mine[0]['peak_vram_mb']} MiB" if mine[0]["peak_vram_mb"] != "" else "n/a (cloud)"
        print(f"{m} | {avg:.1f}s | {blocked}/{len(mine)} | {vram}")
    print(f"\nSaved {out} - rate answers in the 'rating' column (0 wrong, 1 partly, 2 good).")


if __name__ == "__main__":
    asyncio.run(main())
