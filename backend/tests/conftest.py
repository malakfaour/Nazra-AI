import pytest

from app import history, vlm
from app.config import settings


@pytest.fixture(autouse=True)
def _history_in_tmp(tmp_path, monkeypatch):
    """Tests never touch the real data/qa_history.jsonl."""
    monkeypatch.setattr(settings, "qa_history_file", tmp_path / "qa_history.jsonl")
    monkeypatch.setattr(history, "_items", [])


@pytest.fixture(autouse=True)
def _no_real_gemini_translation(monkeypatch):
    """Tests never call the real Gemini to translate a question; the pipeline then falls back to
    the (stubbed) Whisper translation. Tests about the Gemini translation override this."""
    async def unavailable(text):
        raise vlm.VLMUnavailable("translation disabled in tests")

    monkeypatch.setattr(vlm, "translate_to_english", unavailable)


@pytest.fixture(autouse=True)
def _no_face_model(monkeypatch, request):
    """Most tests use synthetic images without faces and no model file: detection finds nothing.
    test_face_blur.py exercises the real behaviour (blur, fail closed)."""
    if request.module.__name__.endswith("test_face_blur"):
        return
    from app import face_blur

    monkeypatch.setattr(face_blur, "find_faces", lambda img: [])
