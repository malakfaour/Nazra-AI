import pytest


@pytest.fixture(autouse=True)
def _no_face_model(monkeypatch, request):
    """The ingest tests use synthetic images without faces and no model file: detection finds
    nothing. test_face_blur.py exercises the real behaviour (blur, fail closed)."""
    if request.module.__name__.endswith("test_face_blur"):
        return
    import face_blur

    monkeypatch.setattr(face_blur, "find_faces", lambda img: [])
