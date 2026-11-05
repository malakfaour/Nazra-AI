"""The real /ask pipeline: audio -> Whisper -> search -> VLM -> safety filter -> answer."""
import asyncio

from . import safety, stt
from .config import settings
from .events import hub
from .schemas import AskResponse
from .search import fetch_image, search_frames

STRICTER = (
    "\n\nIMPORTANT: your previous answer used a forbidden word. Do not use the words safe, "
    "clear, danger-free or similar. Only state what is visible."
)


async def run(audio_path: str, language: str) -> AskResponse:
    await hub.publish("status", "transcribing")
    hint = None if language == "auto" else language
    text, lang, _ = await asyncio.to_thread(stt.transcribe, audio_path, hint)
    if lang not in stt.SUPPORTED:
        lang = "en"

    await hub.publish("status", "searching", transcript=text)
    # CLIP search works best in English
    search_text = text if lang == "en" else await asyncio.to_thread(stt.translate_to_english, audio_path)
    frames = await search_frames(search_text, k=settings.max_frames)
    top = max((f.score for f in frames), default=0.0)

    if not frames or top < settings.search_min_score:
        return AskResponse(
            transcript=text, language=lang, answer=safety.not_sure(lang), frame_ids=[], confidence=top
        )

    await hub.publish("status", "answering", frames=[f.id for f in frames])
    from .vlm import ask_vlm

    images = [await fetch_image(f) for f in frames]
    prompt = safety.build_user_prompt(text, lang, frames)
    answer, blocked = "", True
    for _ in range(2):  # one retry with a stricter prompt if the filter fires
        raw = await ask_vlm(prompt, images)
        answer, blocked = safety.review(raw, lang)
        if not blocked:
            break
        prompt += STRICTER
    return AskResponse(
        transcript=text,
        language=lang,
        answer=answer,
        frame_ids=[f.id for f in frames],
        confidence=0.0 if blocked else min(1.0, top),
    )
