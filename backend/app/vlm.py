"""Vision-language model: Gemini (cloud API, default) or a local Hugging Face model.

VLM_PROVIDER=gemini  -> Gemini Interactions API over HTTPS (httpx). No model download, no GPU.
VLM_PROVIDER=local   -> Hugging Face transformers on the GPU (offline fallback). Needs
                        requirements-local.txt and PyTorch with CUDA. Loads lazily, stays loaded.
Heavy imports (torch, transformers) happen inside functions so tests and mock mode need no GPU.
"""
import asyncio
import base64
import gc
import io
import re
import threading

import httpx

from .config import settings
from .safety import SYSTEM_PROMPT


class VLMUnavailable(RuntimeError):
    """The model could not answer (no API key, network down, rate limit, ...)."""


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


def _jpeg_b64(data: bytes) -> str:
    """Downscale + re-encode as JPEG before upload (smaller request, faster answer)."""
    buf = io.BytesIO()
    _prep(data).save(buf, format="JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _interaction_text(body: dict) -> str:
    """Pull the answer text out of an Interactions API response (skips thoughts)."""
    if isinstance(body.get("output_text"), str):
        return body["output_text"]
    for step in reversed(body.get("steps") or []):
        texts = [
            b.get("text", "")
            for b in step.get("content") or []
            if isinstance(b, dict) and b.get("type", "text") == "text" and b.get("text")
        ]
        if texts:
            return "".join(texts)
    return ""


# tests swap this for httpx.MockTransport
_transport: httpx.AsyncBaseTransport | None = None


async def _gemini(prompt: str, images: list[bytes], model_id: str | None, system: str) -> str:
    if not settings.gemini_api_key:
        raise VLMUnavailable("GEMINI_API_KEY is not set in .env")
    body = {
        "model": model_id or settings.gemini_model,
        "system_instruction": system,
        # Google recommends the text before the images
        "input": [{"type": "text", "text": prompt}]
        + [{"type": "image", "mime_type": "image/jpeg", "data": _jpeg_b64(b)} for b in images],
        "generation_config": {
            "max_output_tokens": settings.gemini_max_output_tokens,
            "thinking_level": "minimal",  # short spoken answers; thinking only adds latency
        },
    }
    headers = {"x-goog-api-key": settings.gemini_api_key, "Api-Revision": settings.gemini_api_revision}
    async with httpx.AsyncClient(timeout=settings.gemini_timeout_s, transport=_transport) as c:
        for attempt in range(2):  # one retry on rate limit / overload / a network hiccup
            try:
                r = await c.post(settings.gemini_url, json=body, headers=headers)
            except httpx.TransportError as e:  # dropped connection, DNS, timeout
                if attempt == 0:
                    await asyncio.sleep(1.5)
                    continue
                # repr: str() of httpx timeouts is empty, which hid the cause in the logs
                raise VLMUnavailable(f"Gemini request failed: {e!r}") from e
            except httpx.HTTPError as e:
                raise VLMUnavailable(f"Gemini request failed: {e!r}") from e
            if r.status_code in (429, 500, 503) and attempt == 0:
                await asyncio.sleep(1.5)
                continue
            if r.status_code != 200:
                raise VLMUnavailable(f"Gemini HTTP {r.status_code}: {r.text[:300]}")
            return _interaction_text(r.json())
    raise VLMUnavailable("Gemini did not answer")


TRANSLATE_SYSTEM = (
    "You translate a spoken question into English for an image search. "
    "Reply with the English translation only: no quotes, no explanation. "
    "Keep names, numbers and any sign text exactly as said."
)


async def translate_to_english(text: str) -> str:
    """Arabic/French transcript -> English, for CLIP search and the English routing rules.

    Whisper's own translate pass (small model, beam 1) often garbles short Arabic questions,
    which made the search miss frames it finds easily with a correct English question.
    Raises VLMUnavailable when Gemini can't be reached, so the caller can fall back to Whisper.
    """
    if settings.vlm_provider != "gemini":
        raise VLMUnavailable("text translation needs the Gemini provider")
    out = (await _gemini(text, [], None, TRANSLATE_SYSTEM)).strip().strip('"“”')
    if not out:
        raise VLMUnavailable("Gemini returned an empty translation")
    return out


async def ask_vlm(
    prompt: str,
    images: list[bytes],
    model: str | None = None,
    system: str = SYSTEM_PROMPT,
) -> str:
    if settings.vlm_provider == "gemini":
        raw = await _gemini(prompt, images, model, system)
    elif settings.vlm_provider == "local":
        try:
            raw = await asyncio.to_thread(_generate, prompt, images, model, system)
        except ImportError as e:
            raise VLMUnavailable(
                "VLM_PROVIDER=local needs PyTorch + requirements-local.txt (see README)"
            ) from e
    else:
        raise VLMUnavailable(f"Unknown VLM_PROVIDER {settings.vlm_provider!r} (use gemini or local)")
    # some models emit a reasoning block; never speak it aloud
    return re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
