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


_UNAVAILABLE = {
    "en": "Sorry, I can't answer right now. Please try again in a moment.",
    "ar": "عذرًا، لا أستطيع الإجابة الآن. حاول مرة أخرى بعد قليل.",
    "fr": "Désolé, je ne peux pas répondre pour le moment. Réessayez dans un instant.",
}


def not_sure(lang: str) -> str:
    return _NOT_SURE.get(lang, _NOT_SURE["en"])


def unavailable(lang: str) -> str:
    """Spoken when the vision model cannot be reached (network, API key, rate limit)."""
    return _UNAVAILABLE.get(lang, _UNAVAILABLE["en"])


def violates(text: str) -> bool:
    """True if the text contains a banned claim in ANY supported language."""
    return any(rx.search(text) for rx in _BANNED_RE.values())


# Scripts none of our languages use. Small VLMs sometimes leak Chinese tokens into Arabic
# answers ("ولا有任何 نص"), which text-to-speech reads as garbage.
_ALIEN_SCRIPT = re.compile(
    r"[Ѐ-ӿ฀-๿぀-ヿ㐀-䶿一-鿿가-힯豈-﫿]"
)
_LATIN_WORD = re.compile(r"[A-Za-zÀ-ÿ]+")
_ARABIC_WORD = re.compile(r"[ء-يٱ-ۓ]+")


def wrong_script(text: str, lang: str, allowed: str = "") -> bool:
    """True if the answer mixes in words from a script the user's language does not use.

    Arabic answers may not contain Latin words ("مirror", "taps"), and English/French answers
    may not contain Arabic words, UNLESS the word appears in `allowed` (OCR text from the
    frames, or the question), because quoting a sign exactly is required.
    """
    if _ALIEN_SCRIPT.search(text):
        return True
    words = _LATIN_WORD.findall(text) if lang == "ar" else _ARABIC_WORD.findall(text)
    allowed = allowed.lower()
    return any(w.lower() not in allowed for w in words)


def problem(text: str, lang: str, allowed: str = "") -> str | None:
    """Why an answer must not be spoken: "empty", "banned", "script", or None if it is fine."""
    text = (text or "").strip()
    if not text:
        return "empty"
    if violates(text):
        return "banned"
    if wrong_script(text, lang, allowed):
        return "script"
    return None


def review(text: str, lang: str, allowed: str = "") -> tuple[str, bool]:
    """Return (text_to_speak, was_blocked)."""
    if problem(text, lang, allowed):
        return not_sure(lang), True
    return text.strip(), False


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
