"""Settings loaded from the shared .env in the repo root (see .env.example)."""
import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[1]
load_dotenv(BACKEND_DIR.parent / ".env")


def _flag(name: str, default: str) -> bool:
    return os.getenv(name, default) == "1"


class Settings:
    host: str = os.getenv("BACKEND_HOST", "0.0.0.0")
    port: int = int(os.getenv("BACKEND_PORT", "8000"))
    search_url: str = os.getenv("SEARCH_URL", "http://localhost:8001")
    whisper_model: str = os.getenv("WHISPER_MODEL", "small")
    # CPU by default: Whisper small needs no GPU or PyTorch (a few seconds for a short question)
    whisper_device: str = os.getenv("WHISPER_DEVICE", "cpu")
    whisper_compute_type: str = os.getenv("WHISPER_COMPUTE_TYPE", "int8")
    # load Whisper in the background at startup, so the first question isn't ~30 s slower
    whisper_preload: bool = os.getenv("WHISPER_PRELOAD", "1") == "1"
    # "gemini" (cloud API, default: no model download) or "local" (Hugging Face model on the GPU,
    # needs requirements-local.txt + PyTorch; offline fallback)
    vlm_provider: str = os.getenv("VLM_PROVIDER", "gemini").lower()
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "")
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    gemini_url: str = os.getenv("GEMINI_URL", "https://generativelanguage.googleapis.com/v1beta/interactions")
    gemini_api_revision: str = os.getenv("GEMINI_API_REVISION", "2026-05-20")
    gemini_timeout_s: float = float(os.getenv("GEMINI_TIMEOUT_S", "20"))
    gemini_max_output_tokens: int = int(os.getenv("GEMINI_MAX_OUTPUT_TOKENS", "300"))
    # local provider only: Hugging Face model id (downloaded automatically on first use)
    vlm_model: str = os.getenv("VLM_MODEL", "Qwen/Qwen3-VL-2B-Instruct")
    vlm_quant: str = os.getenv("VLM_QUANT", "4bit")  # "4bit" (bitsandbytes, saves VRAM) or "none" (fp16)
    vlm_max_side: int = int(os.getenv("VLM_MAX_SIDE", "768"))  # frames are downscaled to this (less VRAM)
    vlm_max_new_tokens: int = int(os.getenv("VLM_MAX_NEW_TOKENS", "120"))
    search_min_score: float = float(os.getenv("SEARCH_MIN_SCORE", "0.5"))
    max_frames: int = int(os.getenv("MAX_FRAMES", "3"))  # frames sent to the VLM per question
    # "What's in front of me?" questions use the newest frames from the last NOW_WINDOW_S seconds
    # (no score threshold). Kept frames are sparse when the view does not change, so keep it wide.
    # 60 s: Rana's grabber needs ~12 s per frame (up to ~50 s for text pages) and stamps frames with
    # the capture time, so a 30 s window often had no stored frame yet
    now_window_s: int = int(os.getenv("NOW_WINDOW_S", "60"))
    now_frames: int = int(os.getenv("NOW_FRAMES", "2"))
    capture_max_bytes: int = int(os.getenv("CAPTURE_MAX_BYTES", "10000000"))
    live_interval_s: float = float(os.getenv("LIVE_INTERVAL_S", "5"))
    live_fresh_s: int = int(os.getenv("LIVE_FRESH_S", "60"))
    live_change_threshold: float = float(os.getenv("LIVE_CHANGE_THRESHOLD", "0.06"))
    # MOCK=1: /ask returns canned answers (no GPU needed; what Nour and Rana develop against)
    mock: bool = _flag("MOCK", "1")
    # MOCK_SEARCH=1: use images from TEST_IMAGES_DIR instead of calling Rana's /search
    mock_search: bool = _flag("MOCK_SEARCH", "0")
    test_images_dir: Path = Path(os.getenv("TEST_IMAGES_DIR", str(BACKEND_DIR / "test_images")))
    # Q&A history survives restarts; entries older than FRAME_RETENTION_HOURS are dropped (privacy)
    # a relative path is taken from the repo root (where .env is), not from where uvicorn runs
    qa_history_file: Path = BACKEND_DIR.parent / os.getenv("QA_HISTORY_FILE", "backend/data/qa_history.jsonl")
    retention_hours: float = float(os.getenv("FRAME_RETENTION_HOURS", "4"))
    # browsers (Nour's dashboard, Rana's timeline page) may call this API; comma-separated or *
    cors_origins: list[str] = [o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",") if o.strip()]


settings = Settings()
