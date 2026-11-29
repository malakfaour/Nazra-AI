"""Hybrid ranking for POST /search (Rana).

Final score (0-1) = 1 - (1 - a * clip_score) * (1 - b * text_score)   (a "noisy OR": either signal alone can
score high, both together score higher). a = SEARCH_CLIP_STRENGTH (default 0.7), b = SEARCH_TEXT_STRENGTH
(default 0.9). So a perfect visual match alone scores 0.7 and an exact text match alone scores 0.9, both above
the assistant's SEARCH_MIN_SCORE of 0.25. Tune the constants on the real test set.

clip_score: CLIP text-to-image cosine similarity is small even for good matches (about 0.15 for unrelated,
            0.30+ for a clear match), so it is rescaled from [SEARCH_CLIP_LOW, SEARCH_CLIP_HIGH] to [0, 1].
text_score: share of the query's content words found (with a fuzzy match, so OCR slips like "D0" or "ENTFR"
            still count) in the frame's OCR text and object labels.
"""
import os
import re
from difflib import SequenceMatcher

_STOP = {
    "the", "and", "for", "are", "was", "were", "what", "where", "which", "who", "whom", "when", "how",
    "this", "that", "there", "with", "from", "into", "onto", "about", "just", "did", "does", "can", "you",
    "last", "ago", "today", "yesterday", "find", "located", "location", "please",
    "your", "front", "saw", "see", "seen", "written", "say", "says", "said", "have", "has", "had", "any",
}


_STOP_AR = {
    "ما", "ماذا", "هل", "هو", "هي", "هذا", "هذه", "ذلك", "تلك", "في", "من", "على", "عن", "الى", "إلى", "التي",
    "الذي", "كان", "كانت", "يوجد", "توجد", "لدي", "لي", "انا", "أنا", "اين", "أين", "كيف", "متى", "هناك",
    "امامي", "أمامي", "الان", "الآن", "مكتوب", "يقول", "تقول", "اقرا", "اقرأ", "قصة", "ترى", "تري", "شيء",
}
_AR_MARKS = re.compile("[\u064B-\u065F\u0670\u0640]")      # diacritics and tatweel
_AR_PREFIX = ("وال", "بال", "كال", "فال", "لل", "ال")


def _norm_ar(t: str) -> str:
    """Make Arabic spellings comparable: drop diacritics, unify alef/ya/ta-marbuta, strip the 'al' prefix."""
    t = _AR_MARKS.sub("", t)
    t = re.sub("[أإآٱ]", "ا", t).replace("ى", "ي").replace("ة", "ه")
    for p in _AR_PREFIX:
        if t.startswith(p) and len(t) - len(p) >= 3:
            return t[len(p):]
    return t


_STOP_AR = {_norm_ar(w) for w in _STOP_AR}


FUZZY_MIN_LEN = 5      # shorter query words need an exact match on frames with a lot of text
SHORT_TEXT_WORDS = 8   # a frame with at most this many distinct words counts as short text (sign, label)


def _tokens(text: str) -> list[str]:
    return [_norm_ar(t) for t in re.findall(r"\w+", _AR_MARKS.sub("", text.lower())) if len(t) >= 3]


def text_score(query: str, ocr_text: str, objects: list[str]) -> float:
    q = [t for t in _tokens(query) if t not in _STOP and t not in _STOP_AR]
    if not q:
        return 0.0
    have = set(_tokens(ocr_text)) | {t for o in objects for t in _tokens(o)}
    # A short query word ("car", "red") fuzzy-matches some word ("care", "read") on any page full of text, so
    # short words must match exactly there. On short text (a sign or label) the fuzzy match stays on for them,
    # because that is where OCR slips like "EXT" for "EXIT" happen.
    short_text = len(have) <= SHORT_TEXT_WORDS

    def found(t: str) -> bool:
        if t in have:
            return True
        if len(t) < FUZZY_MIN_LEN and not short_text:
            return False
        return any(SequenceMatcher(None, t, h).ratio() >= 0.8 for h in have)

    return sum(1 for t in q if found(t)) / len(q)


def clip_score(sim: float, low: float | None = None, high: float | None = None) -> float:
    low = float(os.getenv("SEARCH_CLIP_LOW", "0.15")) if low is None else low
    high = float(os.getenv("SEARCH_CLIP_HIGH", "0.33")) if high is None else high
    return min(1.0, max(0.0, (sim - low) / (high - low)))


def rank(candidates: list[dict], query: str, original: str | None = None) -> list[dict]:
    """Add a 'score' to each candidate (needs 'sim', 'ocr_text', 'objects') and sort best first,
    newest first on ties."""
    a = float(os.getenv("SEARCH_CLIP_STRENGTH", "0.7"))
    b = float(os.getenv("SEARCH_TEXT_STRENGTH", "0.9"))
    # "original" = the question as spoken (e.g. Arabic). CLIP uses the English query (already ranked into "sim");
    # the OCR match takes the better of the two. Missing or identical to the query: nothing changes.
    original = (original or "").strip()
    use_original = bool(original) and original != query.strip()
    out = []
    for c in candidates:
        ts = text_score(query, c["ocr_text"], c["objects"])
        if use_original:
            ts = max(ts, text_score(original, c["ocr_text"], c["objects"]))
        score = 1 - (1 - a * clip_score(c["sim"])) * (1 - b * ts)
        out.append({**c, "score": round(score, 4)})
    out.sort(key=lambda c: (c["score"], c["captured_at"]), reverse=True)
    return out
