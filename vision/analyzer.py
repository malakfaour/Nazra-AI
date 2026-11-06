"""Heavy models for the vision service (Rana): OCR (EasyOCR EN + AR) and CLIP (embedding + zero-shot labels).

Models load once and are reused. Imports are inside the loaders so importing this file is cheap.
"""
import os
import re

import numpy as np
from PIL import Image

LABELS = ["door", "stairs", "sign", "person", "car", "table", "chair", "window",
          "elevator", "bottle", "product label", "street"]
# Never reported, but they give CLIP somewhere to put a picture that fits none of LABELS. Without them every
# image is forced onto one of the 12 labels (a dark door plaque was labelled "elevator" at 0.88).
DISTRACTORS = ["name plate", "wall", "dark room", "room interior", "building", "poster", "text document", "package"]
ALL_LABELS = LABELS + DISTRACTORS
LABEL_MIN_PROB = float(os.getenv("LABEL_MIN_PROB", "0.6"))  # only report labels CLIP is this sure about (tuned on label_probs.py output)
LABEL_TOP_N = 3
MIN_OCR_SIDE = 640   # enlarge images smaller than this before OCR
EN_MIN_CONF = 0.3    # ignore English-reader results less sure than this
_ARABIC_LETTER = re.compile(r"[\u0621-\u064A]")


def _box(bbox) -> tuple[float, float, float, float]:
    xs, ys = [p[0] for p in bbox], [p[1] for p in bbox]
    return min(xs), min(ys), max(xs), max(ys)


def _center_inside(bbox, other) -> bool:
    x0, y0, x1, y1 = _box(bbox)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    a0, b0, a1, b1 = _box(other)
    return a0 <= cx <= a1 and b0 <= cy <= b1


def merge_ocr(en_results: list, ar_results: list) -> str:
    """Combine EasyOCR results [(bbox, text, confidence), ...] from the English-only and the Arabic+English reader.

    The English reader reads Arabic lines as Latin junk ("Jg ~JI"), and the mixed reader confuses Latin letters
    with Arabic look-alikes. So: Arabic words (2+ Arabic letters) come only from the mixed reader, and English
    results are kept only if they are confident and do not sit on a line where Arabic was found.
    """
    arabic_lines = [bbox for bbox, text, _ in ar_results if len(_ARABIC_LETTER.findall(text)) >= 2]
    english = [text for bbox, text, conf in en_results
               if conf >= EN_MIN_CONF and not any(_center_inside(bbox, a) for a in arabic_lines)]
    arabic = [w for _, text, _ in ar_results for w in text.split() if len(_ARABIC_LETTER.findall(w)) >= 2]
    return " ".join(english + arabic).strip()


class Analyzer:
    def __init__(self):
        self._ready = False

    def warmup(self) -> None:
        if self._ready:
            return
        import easyocr
        import open_clip
        import torch

        self._torch = torch
        self._en = easyocr.Reader(["en"], gpu=False)
        self._ar = easyocr.Reader(["ar", "en"], gpu=False)
        self._model, _, self._preprocess = open_clip.create_model_and_transforms(
            "ViT-B-32", pretrained="laion2b_s34b_b79k")
        self._model.eval()
        self._tok = open_clip.get_tokenizer("ViT-B-32")
        with torch.no_grad():
            t = self._model.encode_text(self._tok([f"a photo of a {l}" for l in ALL_LABELS]))
            self._label_feats = t / t.norm(dim=-1, keepdim=True)
        self._ready = True

    def ocr(self, img: Image.Image) -> str:
        """English from the English-only reader, Arabic from the mixed reader; see merge_ocr()."""
        self.warmup()
        long_side = max(img.size)
        if long_side < MIN_OCR_SIDE:  # small images (far-away signs, thumbnails) read much better enlarged
            k = min(4.0, MIN_OCR_SIDE / long_side)
            img = img.resize((round(img.width * k), round(img.height * k)), Image.LANCZOS)
        arr = np.array(img)
        en = self._en.readtext(arr, detail=1, paragraph=False)
        ar = self._ar.readtext(arr, detail=1, paragraph=False)
        return merge_ocr(en, ar)

    def embed_and_label(self, img: Image.Image) -> tuple[np.ndarray, list[str]]:
        self.warmup()
        with self._torch.no_grad():
            f = self._model.encode_image(self._preprocess(img).unsqueeze(0))
            f = f / f.norm(dim=-1, keepdim=True)
            probs = (100 * f @ self._label_feats.T).softmax(dim=-1)[0]
        real = probs[:len(LABELS)]  # distractor labels are never reported
        objects = [LABELS[i] for i in real.argsort(descending=True)[:LABEL_TOP_N].tolist()
                   if real[i] > LABEL_MIN_PROB]
        return f[0].numpy().astype(np.float32), objects

    def embed_text(self, text: str) -> np.ndarray:
        self.warmup()
        with self._torch.no_grad():
            q = self._model.encode_text(self._tok([text]))
            q = q / q.norm(dim=-1, keepdim=True)
        return q[0].numpy().astype(np.float32)

    def label_probs(self, img: Image.Image) -> dict[str, float]:
        """Zero-shot label probabilities for one image (used by label_probs.py to tune LABEL_MIN_PROB)."""
        self.warmup()
        with self._torch.no_grad():
            f = self._model.encode_image(self._preprocess(img).unsqueeze(0))
            f = f / f.norm(dim=-1, keepdim=True)
            probs = (100 * f @ self._label_feats.T).softmax(dim=-1)[0]
        return dict(zip(ALL_LABELS, probs.tolist()))
