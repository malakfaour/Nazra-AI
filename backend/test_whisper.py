"""Benchmark faster-whisper on an English and an Arabic clip (CPU by default, no PyTorch needed).

Usage (from /backend, venv active):
    python test_whisper.py clips/en.m4a clips/ar.m4a
    python test_whisper.py clips/en.m4a clips/ar.m4a --models small large-v3-turbo
    python test_whisper.py clips/en.m4a clips/ar.m4a --device cuda      (GPU, needs PyTorch/CUDA libs)
Prints the transcript, the English translation (used for the image search) and timings.
"""
import argparse
import time

from app.config import settings


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("clips", nargs="+")
    ap.add_argument("--models", nargs="+", default=[settings.whisper_model])
    ap.add_argument("--device", default=settings.whisper_device, choices=["cpu", "cuda"])
    ap.add_argument("--compute", default=None, help="default: int8 on cpu, int8_float16 on cuda")
    args = ap.parse_args()
    compute = args.compute or ("int8" if args.device == "cpu" else "int8_float16")

    if args.device == "cuda":
        try:
            import torch  # noqa: F401  (loads the CUDA libraries faster-whisper needs on Windows)
        except ImportError:
            pass
    from faster_whisper import WhisperModel

    print(f"device={args.device} compute={compute}\n")
    rows = []
    for name in args.models:
        t0 = time.time()
        model = WhisperModel(name, device=args.device, compute_type=compute)
        load_s = time.time() - t0
        for clip in args.clips:
            t0 = time.time()
            segments, info = model.transcribe(clip, beam_size=5, vad_filter=True)
            text = " ".join(s.text.strip() for s in segments)
            took = time.time() - t0
            t0 = time.time()
            segments, _ = model.transcribe(clip, task="translate", beam_size=5, vad_filter=True)
            english = " ".join(s.text.strip() for s in segments)
            took_tr = time.time() - t0
            print(f"[{name}] {clip}")
            print(f"  language: {info.language} (p={info.language_probability:.2f})  "
                  f"audio: {info.duration:.1f}s  transcribe: {took:.2f}s  translate: {took_tr:.2f}s")
            print(f"  text:    {text}")
            print(f"  english: {english}\n")
            rows.append((name, clip, info.language, info.duration, took, took_tr))
        print(f"[{name}] load {load_s:.1f}s\n")
        del model

    print("SUMMARY (copy into your results table)")
    print("model | clip | lang | audio s | transcribe s | translate s")
    for r in rows:
        print(f"{r[0]} | {r[1]} | {r[2]} | {r[3]:.1f} | {r[4]:.2f} | {r[5]:.2f}")


if __name__ == "__main__":
    main()
