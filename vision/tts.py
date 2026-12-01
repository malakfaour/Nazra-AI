"""Text to speech (Rana). Runs on the laptop, so the phone needs no installed voice.

Engine = TTS_ENGINE in .env:
  supertonic (default)  Supertonic 3, English + Arabic + 29 more. Files in TTS_SUPERTONIC_DIR (default models/supertonic):
                          onnx/            (from the supertonic-3 download: *.onnx, tts.json, unicode_indexer.json)
                          voice_styles/    (M1.json ... F5.json)
  piper                 Piper voices in TTS_VOICES_DIR (default models/piper): en_US-lessac-medium, ar_JO-kareem-medium
Each engine loads once (at start-up if the files are there) and answers synthesize(text, language) -> WAV bytes.
Long text is split into chunks of at most MAX_CHUNK characters (sentence, then clause, then word boundaries) and
spoken in order, so nothing is cut off.
"""
import io
import os
import re
import threading
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VOICE_NAMES = {"en": "en_US-lessac-medium", "ar": "ar_JO-kareem-medium"}  # Piper
MAX_CHUNK = 200
PAUSE_S = 0.25  # silence between chunks

_SENTENCE = re.compile(r"(?<=[.!?\u061f\u2026])\s+|\n+")
_CLAUSE = re.compile(r"(?<=[,;:\u060c\u061b])\s+")


class TTSUnavailable(RuntimeError):
    """The engine or its voice files are missing."""


def normalise_language(language: str | None) -> str:
    code = (language or "en").lower().replace("_", "-").split("-")[0]
    return code if code in VOICE_NAMES else "en"


def _resolve(path: Path | str) -> Path:
    chosen = Path(path).expanduser()
    return chosen if chosen.is_absolute() else ROOT / chosen  # relative paths count from the repo root


def _pack(parts: list[str], max_len: int) -> list[str]:
    """Join consecutive parts with a space while the chunk stays within max_len."""
    out, cur = [], ""
    for part in parts:
        if cur and len(cur) + 1 + len(part) > max_len:
            out.append(cur)
            cur = part
        else:
            cur = f"{cur} {part}" if cur else part
    if cur:
        out.append(cur)
    return out


def _fit(sentence: str, max_len: int) -> list[str]:
    """One sentence -> pieces of at most max_len: clauses first, then words. Never drops text."""
    if len(sentence) <= max_len:
        return [sentence]
    pieces: list[str] = []
    for clause in _CLAUSE.split(sentence):
        if len(clause) <= max_len:
            pieces.append(clause)
        else:
            pieces.extend(_pack(clause.split(), max_len) if " " in clause else
                          [clause[i:i + max_len] for i in range(0, len(clause), max_len)])
    return _pack(pieces, max_len)


def split_text(text: str, max_len: int = MAX_CHUNK) -> list[str]:
    sentences = [s.strip() for s in _SENTENCE.split(text.strip()) if s.strip()]
    pieces: list[str] = []
    for sentence in sentences:
        pieces.extend(_fit(sentence, max_len))
    return _pack(pieces, max_len)


def wav_bytes(samples, sample_rate: int) -> bytes:
    """Mono float samples in [-1, 1] -> 16-bit WAV file bytes."""
    import numpy as np

    pcm = (np.clip(np.asarray(samples, dtype=np.float32), -1.0, 1.0) * 32767).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(int(sample_rate))
        w.writeframes(pcm.tobytes())
    return buf.getvalue()


class SupertonicTTS:
    def __init__(self, model_dir: Path | str | None = None, voice: str | None = None):
        self.dir = _resolve(model_dir or os.getenv("TTS_SUPERTONIC_DIR", "models/supertonic"))
        self.voice = voice or os.getenv("TTS_VOICE", "M1")
        self.speed = float(os.getenv("TTS_SPEED", "1.05"))
        self.steps = int(os.getenv("TTS_STEPS", "8"))
        self._engine = None
        self._style = None
        self._lock = threading.Lock()  # one synthesis at a time

    def _load(self) -> None:
        if self._engine is not None:
            return
        onnx = self.dir / "onnx"
        style = self.dir / "voice_styles" / f"{self.voice}.json"
        for needed in (onnx / "tts.json", onnx / "vector_estimator.onnx", style):
            if not needed.exists():
                raise TTSUnavailable(f"Supertonic file not found: {needed}")
        try:
            import supertonic_helper as helper
        except ImportError as e:
            raise TTSUnavailable(f"Supertonic needs numpy and onnxruntime ({e})") from e
        self._engine = helper.load_text_to_speech(str(onnx))
        self._style = helper.load_voice_style([str(style)])

    def warmup(self) -> list[str]:
        with self._lock:
            try:
                self._load()
            except TTSUnavailable:
                return []
        return ["en", "ar"]

    def synthesize(self, text: str, language: str | None = "en") -> bytes:
        import numpy as np

        lang = normalise_language(language)
        chunks = split_text(text)
        if not chunks:
            raise TTSUnavailable("nothing to speak")
        with self._lock:
            self._load()
            rate = int(self._engine.sample_rate)
            pause = np.zeros(int(PAUSE_S * rate), dtype=np.float32)
            parts = []
            for i, chunk in enumerate(chunks):
                wav, duration = self._engine(chunk, lang, self._style, self.steps, self.speed)
                if i:
                    parts.append(pause)
                parts.append(wav[0, : int(rate * float(duration[0]))])
            return wav_bytes(np.concatenate(parts), rate)


class PiperTTS:
    """Alternative engine (TTS_ENGINE=piper)."""

    def __init__(self, voices_dir: Path | str | None = None):
        self.dir = _resolve(voices_dir or os.getenv("TTS_VOICES_DIR", "models/piper"))
        self._voices: dict = {}
        self._lock = threading.Lock()  # Piper voices are not thread-safe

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
        lang = normalise_language(language)
        with self._lock:
            voice = self._voice(lang)
            buf = io.BytesIO()
            with wave.open(buf, "wb") as wav:
                voice.synthesize_wav(text, wav)
            return buf.getvalue()


def make_tts():
    return PiperTTS() if os.getenv("TTS_ENGINE", "supertonic").lower() == "piper" else SupertonicTTS()
