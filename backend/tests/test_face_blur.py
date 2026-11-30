"""Faces are blurred before a phone photo reaches Gemini or history; fail closed without the model."""
import builtins
import io

import numpy as np
import pytest
from fastapi import HTTPException
from PIL import Image

from app import camera_modes, face_blur

FACE = (40, 40, 60, 60)  # x, y, w, h


def noisy(size=(240, 200), seed=1) -> Image.Image:
    rng = np.random.default_rng(seed)
    return Image.fromarray(rng.integers(0, 255, (size[1], size[0], 3), dtype=np.uint8))


def detail(img: Image.Image, box) -> float:
    x, y, w, h = box
    return float(np.asarray(img.convert("L").crop((x, y, x + w, y + h)), dtype=float).std())


def jpeg(img: Image.Image) -> bytes:
    out = io.BytesIO()
    img.save(out, "JPEG", quality=95)
    return out.getvalue()


def test_face_area_is_blurred_and_the_rest_is_untouched():
    img = noisy()
    out = face_blur.blur_regions(img, [FACE])
    assert detail(out, FACE) < detail(img, FACE) * 0.4  # the face loses its detail
    far = (180, 150, 50, 40)
    assert np.array_equal(np.asarray(out.crop((180, 150, 230, 190))), np.asarray(img.crop((180, 150, 230, 190))))
    assert detail(out, far) == pytest.approx(detail(img, far))


def test_padding_covers_more_than_the_detected_box():
    img = noisy()
    out = face_blur.blur_regions(img, [FACE])
    ring = (FACE[0] - 10, FACE[1] - 10, 8, 8)  # just outside the box, inside the 25% padding
    assert detail(out, ring) < detail(img, ring)


def test_blur_faces_counts_faces(monkeypatch):
    monkeypatch.setattr(face_blur, "find_faces", lambda img: [FACE, (150, 30, 40, 40)])
    out, n = face_blur.blur_faces(noisy())
    assert n == 2 and detail(out, FACE) < detail(noisy(), FACE)


def test_missing_model_fails_closed(monkeypatch, tmp_path):
    monkeypatch.setattr(face_blur, "MODEL_PATH", tmp_path / "missing.onnx")
    with pytest.raises(face_blur.FaceBlurUnavailable):
        face_blur.find_faces(noisy())


def test_phone_photo_is_blurred_before_gemini(monkeypatch):
    monkeypatch.setattr(face_blur, "find_faces", lambda img: [FACE])
    original = noisy((240, 200))
    data = camera_modes.normalized_image(jpeg(original))
    sent = Image.open(io.BytesIO(data))
    assert detail(sent, FACE) < detail(original, FACE) * 0.5


def test_phone_photo_is_refused_without_the_face_model(monkeypatch, tmp_path):
    monkeypatch.setattr(face_blur, "MODEL_PATH", tmp_path / "missing.onnx")
    with pytest.raises(HTTPException) as e:
        camera_modes.normalized_image(jpeg(noisy()))
    assert e.value.status_code == 503


def test_phone_photo_is_refused_when_opencv_is_missing(monkeypatch):
    original_import = builtins.__import__

    def without_cv2(name, *args, **kwargs):
        if name == "cv2":
            raise ModuleNotFoundError("No module named 'cv2'")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", without_cv2)
    with pytest.raises(HTTPException) as error:
        camera_modes.normalized_image(jpeg(noisy()))
    assert error.value.status_code == 503
    assert "face blurring is unavailable" in error.value.detail


@pytest.mark.skipif(not face_blur.MODEL_PATH.exists(), reason="YuNet model not downloaded")
def test_real_detector_finds_no_face_in_a_plain_scene():
    sign = Image.new("RGB", (320, 240), (240, 240, 240))
    assert face_blur.find_faces(sign) == []
