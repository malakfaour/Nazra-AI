"""Frame filter (Rana): decide whether a candidate frame is worth keeping.

Drops blurry frames (low Laplacian variance) and short-lived consecutive near-duplicates
(perceptual hash distance). A repeated scene is kept after a bounded interval so a
one-minute-old observation is not lost merely because the camera stayed still.
Thresholds come from .env so they can be tuned on real phone frames:
    FRAME_MIN_SHARPNESS   (default 60)  higher = stricter about blur
    FRAME_DUP_DISTANCE    (default 6)   pHash bits that may differ and still count as a duplicate
    FRAME_DUP_MAX_AGE_S   (default 20)  longest time to suppress a repeated scene
"""
import os
import time
from collections import deque
from dataclasses import dataclass

import cv2
import imagehash
import numpy as np
from PIL import Image

_SHARPNESS_SIDE = 640  # measure at a fixed size so the score does not depend on camera resolution


def sharpness(img: Image.Image) -> float:
    """Variance of the Laplacian on a downscaled grey image. Low = blurry."""
    grey = np.array(img.convert("L"))
    h, w = grey.shape
    scale = _SHARPNESS_SIDE / max(h, w)
    if scale < 1:
        grey = cv2.resize(grey, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    return float(cv2.Laplacian(grey, cv2.CV_64F).var())


@dataclass
class Decision:
    keep: bool
    reason: str  # "ok", "blurry" or "duplicate"
    sharpness: float


class FrameFilter:
    def __init__(self, min_sharpness: float | None = None, dup_distance: int | None = None,
                 memory: int | None = None, max_duplicate_age_s: float | None = None):
        self.min_sharpness = min_sharpness if min_sharpness is not None else float(os.getenv("FRAME_MIN_SHARPNESS", "60"))
        self.dup_distance = dup_distance if dup_distance is not None else int(os.getenv("FRAME_DUP_DISTANCE", "6"))
        n = memory if memory is not None else int(os.getenv("FRAME_DUP_MEMORY", "30"))
        self._recent: deque[imagehash.ImageHash] = deque(maxlen=n)
        self.max_duplicate_age_s = (max_duplicate_age_s if max_duplicate_age_s is not None
                                    else float(os.getenv("FRAME_DUP_MAX_AGE_S", "20")))
        self._last_kept_at: float | None = None

    def check(self, img: Image.Image, now: float | None = None, remember: bool = True) -> Decision:
        """Drop only consecutive short-lived duplicates; retain revisits and periodic evidence."""
        now = time.monotonic() if now is None else now
        s = sharpness(img)
        if s < self.min_sharpness:
            return Decision(False, "blurry", s)
        h = imagehash.phash(img)
        if (self._recent and self._last_kept_at is not None
                and h - self._recent[-1] <= self.dup_distance
                and now - self._last_kept_at < self.max_duplicate_age_s):
            return Decision(False, "duplicate", s)
        if remember:
            self._recent.append(h)
            self._last_kept_at = now
        return Decision(True, "ok", s)

    def remember(self, img: Image.Image, now: float | None = None) -> None:
        """Commit the accepted hash only after the database insert succeeds."""
        self._recent.append(imagehash.phash(img))
        self._last_kept_at = time.monotonic() if now is None else now
