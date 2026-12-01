"""Text to speech with Piper (Rana). Runs on the laptop, so the phone needs no installed voice.

Voices (ONNX + .onnx.json, from rhasspy/piper-voices) live in TTS_VOICES_DIR (default models/piper, from the repo root):
    en_US-lessac-medium.onnx      English
    ar_JO-kareem-medium.onnx      Arabic
Each voice is loaded once, on first use (or at start-up if present), and reused.
"""
import io
import os
import threading
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VOICE_NAMES = {"en": "en_US-lessac-medium", "ar": "ar_JO-kareem-medium"}


class TTSUnavailable(RuntimeError):
    """Piper or the voice file is missing."""


def normalise_language(language: str | None) -> str:
    code = (language or "en").lower().replace("_", "-").split("-")[0]
    return code if code in VOICE_NAMES else "en"


class PiperTTS:
    def __init__(self, voices_dir: Path | str | None = None):
        chosen = Path(voices_dir or os.getenv("TTS_VOICES_DIR", "models/piper")).expanduser()
        self.dir = chosen if chosen.is_absolute() else ROOT / chosen  # relative paths count from the repo root
        self._voices: dict = {}
        self._lock = threading.Lock()  # one synthesis at a time: Piper voices are not thread-safe

    def _voice(self, lang: str):
        if lang not in self._voices:
            path = self.dir / f"{VOICE_NAMES[lang]}.onnx"
            if not path.exists():
                raise TTSUnavailable(f"voice file not found: {path}")
            try:
                from piper import PiperVoice
            except ImportError as e:
                raise TTSUnavailable("piper-tts is not installed (pip install piper-tts)") from e
            self._voices[lang] = PiperVoice.load(str(path))
        return self._voices[lang]

    def warmup(self) -> list[str]:
        """Load every voice that is present; skip the others. Returns the languages loaded."""
        loaded = []
        with self._lock:
            for lang in VOICE_NAMES:
                try:
                    self._voice(lang)
                    loaded.append(lang)
                except TTSUnavailable:
                    pass
        return loaded

    def synthesize(self, text: str, language: str | None = "en") -> bytes:
        """Return a mono 16-bit WAV file as bytes."""
        lang = normalise_language(language)
        with self._lock:
            voice = self._voice(lang)
            buf = io.BytesIO()
            with wave.open(buf, "wb") as wav:
                voice.synthesize_wav(text, wav)
            return buf.getvalue()
