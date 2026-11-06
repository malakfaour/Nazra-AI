"""Heavy models for the vision service (Rana): OCR (EasyOCR EN + AR) and CLIP (embedding + zero-shot labels).

Models load once and are reused. Imports are inside the loaders so importing this file is cheap.
"""
import re

import numpy as np
from PIL import Image

LABELS = ["door", "stairs", "sign", "person", "car", "table", "chair", "window",
          "elevator", "bottle", "product label", "street"]
LABEL_MIN_PROB = 0.15
LABEL_TOP_N = 3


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
            t = self._model.encode_text(self._tok([f"a photo of a {l}" for l in LABELS]))
            self._label_feats = t / t.norm(dim=-1, keepdim=True)
        self._ready = True

    def ocr(self, img: Image.Image) -> str:
        """English from the English-only reader; Arabic words only from the mixed reader
        (it confuses Latin letters with Arabic look-alikes), keeping tokens with 2+ Arabic letters."""
        self.warmup()
        arr = np.array(img)
        en = " ".join(self._en.readtext(arr, detail=0, paragraph=False))
        ar_all = " ".join(self._ar.readtext(arr, detail=0, paragraph=False))
        ar_words = [w for w in ar_all.split() if len(re.findall(r"[ء-ي]", w)) >= 2]
        return " ".join([en] + ar_words).strip()

    def embed_and_label(self, img: Image.Image) -> tuple[np.ndarray, list[str]]:
        self.warmup()
        with self._torch.no_grad():
            f = self._model.encode_image(self._preprocess(img).unsqueeze(0))
            f = f / f.norm(dim=-1, keepdim=True)
            probs = (100 * f @ self._label_feats.T).softmax(dim=-1)[0]
        objects = [LABELS[i] for i in probs.argsort(descending=True)[:LABEL_TOP_N].tolist()
                   if probs[i] > LABEL_MIN_PROB]
        return f[0].numpy().astype(np.float32), objects

    def embed_text(self, text: str) -> np.ndarray:
        self.warmup()
        with self._torch.no_grad():
            q = self._model.encode_text(self._tok([text]))
            q = q / q.norm(dim=-1, keepdim=True)
        return q[0].numpy().astype(np.float32)
