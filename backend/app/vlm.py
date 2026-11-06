"""Vision-language model through Hugging Face transformers (no Ollama).

The model loads lazily on first use and stays on the GPU. Only one VLM is kept loaded at a time.
Heavy imports (torch, transformers) happen inside functions so tests and mock mode need no GPU.
"""
import asyncio
import gc
import io
import re
import threading

from .config import settings
from .safety import SYSTEM_PROMPT

_state: dict = {}
_lock = threading.Lock()


def load(model_id: str | None = None):
    """Return (model, processor), loading the model if needed."""
    model_id = model_id or settings.vlm_model
    with _lock:
        if _state.get("id") == model_id:
            return _state["model"], _state["processor"]
        _unload_locked()
        import torch
        from transformers import AutoModelForImageTextToText, AutoProcessor

        kwargs = {"device_map": {"": 0}, "dtype": torch.float16}
        if settings.vlm_quant == "4bit":
            from transformers import BitsAndBytesConfig

            kwargs["quantization_config"] = BitsAndBytesConfig(
                load_in_4bit=True,
                bnb_4bit_quant_type="nf4",
                bnb_4bit_compute_dtype=torch.float16,
                bnb_4bit_use_double_quant=True,
            )
        model = AutoModelForImageTextToText.from_pretrained(model_id, **kwargs).eval()
        processor = AutoProcessor.from_pretrained(model_id)
        _state.update(id=model_id, model=model, processor=processor)
        return model, processor


def _unload_locked() -> None:
    if not _state:
        return
    _state.clear()
    gc.collect()
    try:
        import torch

        torch.cuda.empty_cache()
    except ImportError:
        pass


def unload() -> None:
    """Free the VLM's VRAM (used between benchmark runs)."""
    with _lock:
        _unload_locked()


def _prep(data: bytes):
    """bytes -> RGB PIL image, downscaled so the longest side is at most vlm_max_side."""
    from PIL import Image

    img = Image.open(io.BytesIO(data)).convert("RGB")
    img.thumbnail((settings.vlm_max_side, settings.vlm_max_side))
    return img


def _generate(prompt: str, images: list[bytes], model_id: str | None, system: str) -> str:
    import torch

    model, processor = load(model_id)
    pil = [_prep(b) for b in images]
    content = [{"type": "image"} for _ in pil] + [{"type": "text", "text": prompt}]
    messages = [
        {"role": "system", "content": [{"type": "text", "text": system}]},
        {"role": "user", "content": content},
    ]
    text = processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    inputs = processor(text=[text], images=pil, return_tensors="pt").to(model.device)
    with _lock, torch.inference_mode():  # one generation at a time on the GPU
        out = model.generate(**inputs, max_new_tokens=settings.vlm_max_new_tokens, do_sample=False, repetition_penalty=1.15, no_repeat_ngram_size=4)
    new_tokens = out[0][inputs["input_ids"].shape[1]:]
    return processor.decode(new_tokens, skip_special_tokens=True).strip()


async def ask_vlm(
    prompt: str,
    images: list[bytes],
    model: str | None = None,
    system: str = SYSTEM_PROMPT,
) -> str:
    raw = await asyncio.to_thread(_generate, prompt, images, model, system)
    # some models emit a reasoning block; never speak it aloud
    return re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
