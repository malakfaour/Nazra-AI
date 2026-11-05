"""Day 2: benchmark faster-whisper on an English and an Arabic clip.

Usage (from /backend, venv active):
    python test_whisper.py clips/en.wav clips/ar.wav
    python test_whisper.py clips/en.wav clips/ar.wav --models small medium
"""
import argparse
import subprocess
import threading
import time

import torch  # imported first: it loads the CUDA libraries faster-whisper needs on Windows
from faster_whisper import WhisperModel


def vram_used_mb() -> int:
    out = subprocess.check_output(
        ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"], text=True
    )
    return int(out.strip().splitlines()[0])


class VramPeak:
    """Samples nvidia-smi in the background and keeps the highest value."""

    def __init__(self):
        self.peak = vram_used_mb()
        self._stop = False
        self._t = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        while not self._stop:
            self.peak = max(self.peak, vram_used_mb())
            time.sleep(0.2)

    def __enter__(self):
        self._t.start()
        return self

    def __exit__(self, *a):
        self._stop = True
        self._t.join()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("clips", nargs="+")
    ap.add_argument("--models", nargs="+", default=["small", "medium"])
    ap.add_argument("--compute", default="int8_float16")
    args = ap.parse_args()

    print(f"torch {torch.__version__} | CUDA available: {torch.cuda.is_available()}")
    baseline = vram_used_mb()
    print(f"VRAM baseline: {baseline} MiB\n")

    rows = []
    for name in args.models:
        with VramPeak() as vp:
            t0 = time.time()
            model = WhisperModel(name, device="cuda", compute_type=args.compute)
            load_s = time.time() - t0
            for clip in args.clips:
                t0 = time.time()
                segments, info = model.transcribe(clip, beam_size=5)
                text = " ".join(s.text.strip() for s in segments)
                took = time.time() - t0
                print(f"[{name}] {clip}")
                print(f"  language: {info.language} (p={info.language_probability:.2f})  "
                      f"audio: {info.duration:.1f}s  time: {took:.2f}s")
                print(f"  text: {text}\n")
                rows.append((name, clip, info.language, info.duration, took))
        print(f"[{name}] load {load_s:.1f}s | peak VRAM {vp.peak} MiB "
              f"(+{vp.peak - baseline} MiB over baseline)\n")
        del model
        torch.cuda.empty_cache()
        time.sleep(2)

    print("SUMMARY (copy into your results table)")
    print("model | clip | lang | audio s | transcribe s")
    for r in rows:
        print(f"{r[0]} | {r[1]} | {r[2]} | {r[3]:.1f} | {r[4]:.2f}")


if __name__ == "__main__":
    main()
