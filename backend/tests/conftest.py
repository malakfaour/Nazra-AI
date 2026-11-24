import pytest

from app import history
from app.config import settings


@pytest.fixture(autouse=True)
def _history_in_tmp(tmp_path, monkeypatch):
    """Tests never touch the real data/qa_history.jsonl."""
    monkeypatch.setattr(settings, "qa_history_file", tmp_path / "qa_history.jsonl")
    monkeypatch.setattr(history, "_items", [])
