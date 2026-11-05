"""Speech to text with faster-whisper. The model loads lazily on first use and stays loaded."""
import threading

from .config import settings

SUPPORTED = {"en", "ar", "fr"}
_model = None
_lock = threading.Lock()


def _get_model():
    global _model
    with _lock:
        if _model is None:
            try:
                import torch  # noqa: F401  (loads the CUDA libraries faster-whisper needs on Windows)
            except ImportError:
                pass
            from faster_whisper import WhisperModel

            _model = WhisperModel(
                settings.whisper_model,
                device=settings.whisper_device,
                compute_type=settings.whisper_compute_type,
            )
        return _model


def transcribe(path: str, language: str | None = None) -> tuple[str, str, float]:
    """Return (text, detected_language, probability). language=None means auto-detect."""
    segments, info = _get_model().transcribe(path, language=language, beam_size=5, vad_filter=True)
    text = " ".join(s.text.strip() for s in segments).strip()
    return text, info.language, info.language_probability


def translate_to_english(path: str) -> str:
    """Whisper's built-in translate task: any spoken language -> English text (for CLIP search)."""
    segments, _ = _get_model().transcribe(path, task="translate", beam_size=5, vad_filter=True)
    return " ".join(s.text.strip() for s in segments).strip()
