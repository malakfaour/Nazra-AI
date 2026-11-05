"""Safety layer. The assistant must NEVER say something is safe, and must admit when unsure.

1. SYSTEM_PROMPT   - tells the VLM to describe only what is visible.
2. review()        - post-filter that blocks "safe", "clear", "no danger" (EN/AR/FR).
3. not_sure()      - fallback used when search scores are low or the filter fires.
Known limitation: the filter is deliberately strict, so a harmless "clear plastic bottle"
or a sign reading "Safe exit" is replaced by the fallback. Over-blocking beats a false
"it's safe" for a blind user.
"""
import re

LANG_NAMES = {"en": "English", "ar": "Arabic", "fr": "French"}

SYSTEM_PROMPT = (
    "You are the eyes of a blind or visually impaired person. You are given a few camera "
    "frames the person recently saw, with any text read from them (OCR) and detected objects.\n"
    "Rules:\n"
    "1. Describe ONLY what is visible in the provided frames. Never guess or invent.\n"
    "2. Answer in 1-2 short sentences, suitable for being spoken aloud.\n"
    "3. NEVER say or imply that anything is safe, clear, free of danger, or free of obstacles. "
    "You cannot know that. Do not give safety advice.\n"
    "4. If the frames do not show enough to answer, say you are not sure.\n"
    "5. If you read text, quote it exactly as it appears.\n"
    "6. Do not identify people. Say 'a person' only.\n"
    "7. Reply in the language the user asked for."
)

_BANNED = {
    "en": r"\b(safe|safely|clear|all clear|no danger|no obstacles?|nothing to worry)\b",
    "ar": r"(آمن|آمنة|بأمان|لا خطر|خالي من الخطر|خالية من الخطر|سالك|سالكة)",
    # "pas sûr" inside "je ne suis pas sûr" is the required hedge, so it is allowed
    "fr": r"((?<!suis pas )\bsûr(e|es|s)?\b|sans danger|en sécurité|aucun danger|\bdégagée?\b)",
}
_BANNED_RE = {k: re.compile(v, re.IGNORECASE) for k, v in _BANNED.items()}

_NOT_SURE = {
    "en": "I'm not sure. I didn't see enough to answer that.",
    "ar": "لست متأكدًا. لم أرَ ما يكفي للإجابة.",
    "fr": "Je ne suis pas sûr. Je n'ai pas vu assez pour répondre.",
}


def not_sure(lang: str) -> str:
    return _NOT_SURE.get(lang, _NOT_SURE["en"])


def violates(text: str) -> bool:
    """True if the text contains a banned claim in ANY supported language."""
    return any(rx.search(text) for rx in _BANNED_RE.values())


def review(text: str, lang: str) -> tuple[str, bool]:
    """Return (text_to_speak, was_blocked)."""
    text = (text or "").strip()
    if not text or violates(text):
        return not_sure(lang), True
    return text, False


def build_user_prompt(question: str, lang: str, frames: list) -> str:
    """frames: objects with .timestamp, .ocr_text, .objects (see app.search.Frame)."""
    lines = []
    for i, f in enumerate(frames, 1):
        lines.append(
            f"Frame {i} (seen at {f.timestamp}): text read: {f.ocr_text or 'none'}; "
            f"objects: {', '.join(f.objects) or 'none'}"
        )
    return (
        "\n".join(lines)
        + f"\n\nQuestion: {question}\nAnswer in {LANG_NAMES.get(lang, 'English')}."
    )
