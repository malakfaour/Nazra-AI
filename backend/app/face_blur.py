"""Blur people's faces before an image is stored or sent to the vision model (privacy).

Used on every photo that reaches the backend from the phone (describe, read text, live mode).
The same logic lives in vision/face_blur.py for frames stored in visual memory.

Detector: OpenCV YuNet (cv2.FaceDetectorYN), model file assets/face_detection_yunet_2023mar.onnx
in the repo root (FACE_MODEL overrides the path). If the model is missing we fail closed:
FaceBlurUnavailable is raised and the image is not used, so no unblurred face leaves the phone.
"""
import io
import os
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

REPO_ROOT = Path(__file__).resolve().parents[2]
MODEL_PATH = Path(os.getenv("FACE_MODEL", str(REPO_ROOT / "assets" / "face_detection_yunet_2023mar.onnx")))
SCORE_THRESHOLD = float(os.getenv("FACE_SCORE_THRESHOLD", "0.6"))
PAD = 0.25  # grow each box so hair, ears and chin are covered too


class FaceBlurUnavailable(RuntimeError):
    """The face detector can't run; the caller must not store or send the image."""


def find_faces(img: Image.Image) -> list[tuple[int, int, int, int]]:
    """Face boxes (x, y, w, h) in pixels."""
    if not MODEL_PATH.exists():
        raise FaceBlurUnavailable(f"face model missing: {MODEL_PATH} (see README, privacy)")
    try:
        import cv2
    except (ImportError, OSError) as exc:
        raise FaceBlurUnavailable("OpenCV is unavailable; install backend requirements") from exc

    bgr = cv2.cvtColor(np.asarray(img.convert("RGB")), cv2.COLOR_RGB2BGR)
    h, w = bgr.shape[:2]
    try:
        detector = cv2.FaceDetectorYN.create(str(MODEL_PATH), "", (w, h), SCORE_THRESHOLD, 0.3, 5000)
        _, faces = detector.detect(bgr)
    except cv2.error as exc:
        raise FaceBlurUnavailable("face detector could not process the image") from exc
    if faces is None:
        return []
    return [(int(f[0]), int(f[1]), int(f[2]), int(f[3])) for f in faces]


def blur_regions(img: Image.Image, boxes: list[tuple[int, int, int, int]]) -> Image.Image:
    """Pixelate, then blur, each (padded) box: irreversible, but the rest of the image is untouched."""
    out = img.convert("RGB").copy()
    width, height = out.size
    for x, y, w, h in boxes:
        px, py = int(w * PAD), int(h * PAD)
        left, top = max(0, x - px), max(0, y - py)
        right, bottom = min(width, x + w + px), min(height, y + h + py)
        if right <= left or bottom <= top:
            continue
        region = out.crop((left, top, right, bottom))
        small = region.resize((max(1, region.width // 12), max(1, region.height // 12)), Image.BILINEAR)
        region = small.resize(region.size, Image.NEAREST).filter(
            ImageFilter.GaussianBlur(radius=max(3, region.width // 25)))
        out.paste(region, (left, top))
    return out


def blur_faces(img: Image.Image) -> tuple[Image.Image, int]:
    """Return (image with faces blurred, number of faces)."""
    boxes = find_faces(img)
    return (blur_regions(img, boxes), len(boxes)) if boxes else (img.convert("RGB"), 0)


def blur_faces_jpeg(data: bytes, quality: int = 85) -> tuple[bytes, int]:
    with Image.open(io.BytesIO(data)) as src:
        img, count = blur_faces(src)
    if count == 0:
        return data, 0
    out = io.BytesIO()
    img.save(out, "JPEG", quality=quality)
    return out.getvalue(), count
