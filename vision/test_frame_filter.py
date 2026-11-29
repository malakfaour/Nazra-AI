import cv2
import numpy as np
from PIL import Image

from frame_filter import FrameFilter, sharpness


def _scene(text: str, seed: int = 0, size=(960, 720)) -> np.ndarray:
    """A synthetic frame with sharp edges: random rectangles plus text."""
    rng = np.random.default_rng(seed)
    img = np.full((size[1], size[0], 3), 240, np.uint8)
    for _ in range(12):
        x, y = int(rng.integers(0, size[0] - 200)), int(rng.integers(0, size[1] - 200))
        w, h = int(rng.integers(40, 200)), int(rng.integers(40, 200))
        color = tuple(int(c) for c in rng.integers(0, 200, 3))
        cv2.rectangle(img, (x, y), (x + w, y + h), color, -1)
    cv2.putText(img, text, (60, 360), cv2.FONT_HERSHEY_SIMPLEX, 3, (0, 0, 0), 6)
    return img


def _pil(a: np.ndarray) -> Image.Image:
    return Image.fromarray(cv2.cvtColor(a, cv2.COLOR_BGR2RGB))


def test_sharp_frame_scores_higher_than_blurred():
    sharp = _scene("EXIT", 1)
    blurred = cv2.GaussianBlur(sharp, (0, 0), 12)
    assert sharpness(_pil(sharp)) > 5 * sharpness(_pil(blurred))


def test_blurry_frame_is_dropped():
    f = FrameFilter(min_sharpness=60, dup_distance=6)
    d = f.check(_pil(cv2.GaussianBlur(_scene("EXIT", 1), (0, 0), 12)))
    assert not d.keep and d.reason == "blurry"


def test_sharp_new_frame_is_kept():
    d = FrameFilter(min_sharpness=60, dup_distance=6).check(_pil(_scene("EXIT", 1)))
    assert d.keep and d.reason == "ok"


def test_near_duplicate_is_dropped():
    f = FrameFilter(min_sharpness=60, dup_distance=6)
    a = _scene("EXIT", 1)
    assert f.check(_pil(a)).keep
    noisy = np.clip(a.astype(int) + np.random.default_rng(5).integers(-3, 4, a.shape), 0, 255).astype(np.uint8)
    d = f.check(_pil(noisy))
    assert not d.keep and d.reason == "duplicate"


def test_different_scene_is_kept():
    f = FrameFilter(min_sharpness=60, dup_distance=6)
    assert f.check(_pil(_scene("EXIT", 1))).keep
    assert f.check(_pil(_scene("DOOR", 2))).keep


def test_memory_is_bounded():
    f = FrameFilter(min_sharpness=0, dup_distance=0, memory=2)
    for seed in range(5):
        f.check(_pil(_scene("A", seed)))
    assert len(f._recent) <= 2


def test_revisited_scene_is_saved_even_when_earlier_hash_is_in_memory():
    f = FrameFilter(min_sharpness=0, dup_distance=6, memory=30)
    laptop = _pil(_scene("LAPTOP", 1))
    bed = _pil(_scene("BED", 2))
    assert f.check(laptop, now=0).keep
    assert f.check(bed, now=2).keep
    assert f.check(laptop, now=4).keep


def test_static_scene_is_saved_again_after_heartbeat_interval():
    f = FrameFilter(min_sharpness=0, dup_distance=6, max_duplicate_age_s=20)
    scene = _pil(_scene("LAPTOP", 1))
    assert f.check(scene, now=0).keep
    assert f.check(scene, now=10).reason == "duplicate"
    assert f.check(scene, now=21).keep
