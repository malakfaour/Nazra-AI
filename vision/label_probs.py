"""Print CLIP's top zero-shot labels for every image in a folder, to choose LABEL_MIN_PROB.

    python label_probs.py            # images in samples/
    python label_probs.py samples
"""
import sys
from pathlib import Path

from PIL import Image

from analyzer import Analyzer

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp"}


def main(folder: str = "samples") -> None:
    analyzer = Analyzer()
    for p in sorted(Path(folder).iterdir()):
        if p.suffix.lower() not in IMAGE_EXT:
            continue
        img = Image.open(p).convert("RGB")
        img.thumbnail((960, 960))
        top = sorted(analyzer.label_probs(img).items(), key=lambda kv: -kv[1])[:4]
        print(f"{p.name:22}" + "   ".join(f"{label} {prob:.2f}" for label, prob in top))


if __name__ == "__main__":
    main(*sys.argv[1:2])
