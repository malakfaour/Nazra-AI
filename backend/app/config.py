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
    whisper_compute_type: str = os.getenv("WHISPER_COMPUTE_TYPE", "int8_float16")
    whisper_device: str = os.getenv("WHISPER_DEVICE", "cuda")
    # Hugging Face model id of the vision-language model (downloaded automatically on first use)
    vlm_model: str = os.getenv("VLM_MODEL", "Qwen/Qwen3-VL-2B-Instruct")
    vlm_quant: str = os.getenv("VLM_QUANT", "4bit")  # "4bit" (bitsandbytes, saves VRAM) or "none" (fp16)
    vlm_max_side: int = int(os.getenv("VLM_MAX_SIDE", "768"))  # frames are downscaled to this (less VRAM)
    vlm_max_new_tokens: int = int(os.getenv("VLM_MAX_NEW_TOKENS", "120"))
    search_min_score: float = float(os.getenv("SEARCH_MIN_SCORE", "0.25"))
    max_frames: int = int(os.getenv("MAX_FRAMES", "3"))  # frames sent to the VLM per question
    # "What's in front of me?" questions use the newest frames from the last NOW_WINDOW_S seconds
    # (no score threshold). Kept frames are sparse when the view does not change, so keep it wide.
    now_window_s: int = int(os.getenv("NOW_WINDOW_S", "30"))
    now_frames: int = int(os.getenv("NOW_FRAMES", "2"))
    # MOCK=1: /ask returns canned answers (no GPU needed; what Nour and Rana develop against)
    mock: bool = _flag("MOCK", "1")
    # MOCK_SEARCH=1: use images from TEST_IMAGES_DIR instead of calling Rana's /search
    mock_search: bool = _flag("MOCK_SEARCH", "0")
    test_images_dir: Path = Path(os.getenv("TEST_IMAGES_DIR", str(BACKEND_DIR / "test_images")))


settings = Settings()
