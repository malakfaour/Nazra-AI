"""VRAM helpers for benchmarks (reads nvidia-smi)."""
import subprocess
import threading
import time


def vram_used_mb() -> int:
    out = subprocess.check_output(
        ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"], text=True
    )
    return int(out.strip().splitlines()[0])


class VramPeak:
    """Context manager: samples nvidia-smi in the background and keeps the highest value."""

    def __init__(self, interval: float = 0.2):
        self.interval = interval
        self.peak = vram_used_mb()
        self._stop = False
        self._t = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        while not self._stop:
            self.peak = max(self.peak, vram_used_mb())
            time.sleep(self.interval)

    def __enter__(self):
        self._t.start()
        return self

    def __exit__(self, *exc):
        self._stop = True
        self._t.join()
