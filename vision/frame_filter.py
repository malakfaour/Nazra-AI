"""Frame filter (Rana): decide whether a candidate frame is worth keeping.

Drops blurry frames (low Laplacian variance) and near-duplicates of recently kept frames
(perceptual hash distance). Thresholds come from .env so they can be tuned on real phone frames:
    FRAME_MIN_SHARPNESS   (default 60)  higher = stricter about blur
    FRAME_DUP_DISTANCE    (default 6)   pHash bits that may differ and still count as a duplicate
    FRAME_DUP_MEMORY      (default 30)  how many recently kept frames to compare against
"""
import os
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
                 memory: int | None = None):
        self.min_sharpness = min_sharpness if min_sharpness is not None else float(os.getenv("FRAME_MIN_SHARPNESS", "60"))
        self.dup_distance = dup_distance if dup_distance is not None else int(os.getenv("FRAME_DUP_DISTANCE", "6"))
        n = memory if memory is not None else int(os.getenv("FRAME_DUP_MEMORY", "30"))
        self._recent: deque[imagehash.ImageHash] = deque(maxlen=n)

    def check(self, img: Image.Image) -> Decision:
        """Judge one frame. A kept frame is remembered so later look-alikes are dropped."""
        s = sharpness(img)
        if s < self.min_sharpness:
            return Decision(False, "blurry", s)
        h = imagehash.phash(img)
        if any(h - old <= self.dup_distance for old in self._recent):
            return Decision(False, "duplicate", s)
        self._recent.append(h)
        return Decision(True, "ok", s)
